"""人物（顔）: 顔の特徴ベクトルを人物ごとにまとめる（クラスタリング）。"""
from __future__ import annotations

import logging
from typing import Optional

import numpy as np

from src.database import DatabaseManager

from .models import (
    DEFAULT_SIMILARITY_THRESHOLD,
    FACE_MODEL_ID,
)

logger = logging.getLogger(__name__)


def cluster_faces(
    db: DatabaseManager,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    min_faces: int = 2,
) -> dict:
    """
    保存済みの全顔ベクトル（128次元）を人物ごとにクラスタリングする。
    ユーザーが名前付け・非表示指定した人物（is_named=1 / ignored=1）は保護し、
    新しい顔が十分似ていればその既存人物へ自動紐付けする。
    """
    rows = db.load_all_faces(FACE_MODEL_ID)
    if not rows:
        return {"total_faces": 0, "people_count": 0, "clustered_faces": 0, "unassigned_faces": 0}

    named_people = db.get_named_people()
    protected_ids = {p["id"] for p in named_people}

    face_ids: list[int] = []
    det_scores: list[float] = []
    bbox_areas: list[float] = []
    current_pids: list[Optional[int]] = []
    vecs: list[np.ndarray] = []

    for r in rows:
        face_ids.append(int(r[0]))
        det_scores.append(float(r[8]))
        bbox_areas.append(float(r[6]) * float(r[7]))
        current_pids.append(r[10])
        v = np.frombuffer(r[9], dtype=np.float32)
        norm = float(np.linalg.norm(v))
        vecs.append(v / max(norm, 1e-12))

    matrix = np.vstack(vecs)  # (M, 128)

    # 1. 既存の保護人物（名前付け済み・非表示）の重心を計算
    protected_centroids: list[tuple[int, np.ndarray]] = []
    for pid in sorted(protected_ids):
        idxs = [i for i, cp in enumerate(current_pids) if cp == pid]
        if not idxs:
            continue
        c = matrix[idxs].mean(axis=0)
        c = c / max(float(np.linalg.norm(c)), 1e-12)
        protected_centroids.append((pid, c))

    existing_assignments: list[tuple[int, int]] = []
    pool_indices: list[int] = []

    if protected_centroids:
        prot_pids = [p[0] for p in protected_centroids]
        prot_mat = np.stack([p[1] for p in protected_centroids], axis=0)
    else:
        prot_pids = []
        prot_mat = None

    for i in range(len(face_ids)):
        cp = current_pids[i]
        if cp in protected_ids:
            # 既に保護人物に割り当てられている顔は維持
            continue
        if prot_mat is not None:
            sims = prot_mat @ matrix[i]
            best_j = int(np.argmax(sims))
            if float(sims[best_j]) >= similarity_threshold:
                existing_assignments.append((prot_pids[best_j], face_ids[i]))
                continue
        pool_indices.append(i)

    # 2. 未割り当ての顔を重心検証付きコサインクラスタリング（品質の高い顔から種を作る）
    pool_indices.sort(key=lambda idx: (det_scores[idx], bbox_areas[idx]), reverse=True)

    cluster_members: list[list[int]] = []
    cluster_sums: list[np.ndarray] = []
    cluster_centroids: list[np.ndarray] = []

    for idx in pool_indices:
        v = matrix[idx]
        if not cluster_centroids:
            cluster_members.append([idx])
            cluster_sums.append(v.copy())
            cluster_centroids.append(v.copy())
            continue

        c_mat = np.stack(cluster_centroids, axis=0)
        sims = c_mat @ v
        best_c = int(np.argmax(sims))
        if float(sims[best_c]) >= similarity_threshold:
            cluster_members[best_c].append(idx)
            cluster_sums[best_c] = cluster_sums[best_c] + v
            c_norm = cluster_sums[best_c] / max(float(np.linalg.norm(cluster_sums[best_c])), 1e-12)
            cluster_centroids[best_c] = c_norm
        else:
            cluster_members.append([idx])
            cluster_sums.append(v.copy())
            cluster_centroids.append(v.copy())

    # 第2パス: 確定した重心へ各顔を再割り当てし、投入順依存のブレを抑える
    if len(cluster_centroids) > 1 and pool_indices:
        c_mat = np.stack(cluster_centroids, axis=0)
        refined: list[list[int]] = [[] for _ in range(len(cluster_centroids))]
        for idx in pool_indices:
            sims = c_mat @ matrix[idx]
            best_c = int(np.argmax(sims))
            if float(sims[best_c]) >= similarity_threshold:
                refined[best_c].append(idx)
        cluster_members = [m for m in refined if m]

    # min_faces 以上あるクラスタだけを「人物_01」… として登録（通行人ノイズを抑制）
    valid_clusters = [m for m in cluster_members if len(m) >= max(1, min_faces)]
    valid_clusters.sort(key=len, reverse=True)

    new_clusters_payload: list[tuple[str, int, list[int]]] = []
    clustered_count = len(existing_assignments) + sum(1 for cp in current_pids if cp in protected_ids)

    for rank, members in enumerate(valid_clusters, start=1):
        # 代表顔: 検出スコアと顔サイズが大きい正面顔を優先
        rep_idx = max(members, key=lambda idx: (det_scores[idx] * 0.7 + min(0.3, bbox_areas[idx] * 3.0)))
        rep_face_id = face_ids[rep_idx]
        member_face_ids = [face_ids[idx] for idx in members]
        new_clusters_payload.append((f"人物_{rank:02d}", rep_face_id, member_face_ids))
        clustered_count += len(member_face_ids)

    db.replace_unnamed_people_and_assign(new_clusters_payload, existing_assignments)
    people = db.list_people_summary(include_ignored=False)

    return {
        "total_faces": len(face_ids),
        "people_count": len(people),
        "clustered_faces": clustered_count,
        "unassigned_faces": max(0, len(face_ids) - clustered_count),
    }
