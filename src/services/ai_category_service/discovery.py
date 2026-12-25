"""AI 自動カテゴリー: 特徴ベクトルからカテゴリー候補と未知のまとまりを見つける。"""
from __future__ import annotations

import logging
import re
from typing import Optional

import numpy as np

from src.config import config
from src.database import DatabaseManager

from .clip_engine import (
    MODEL_ID,
    OnnxClipEngine,
    _engine,
)
from .concepts import DEFAULT_CONCEPT_CATALOG, ConceptSpec
from .moves import default_destination, last_folder_number

logger = logging.getLogger(__name__)


_SCREENSHOT_RE = re.compile(
    r"(screenshot|screen[\s_-]?shot|スクリーンショット|スクショ|snip|capture_\d+)",
    re.IGNORECASE,
)


def _build_concept_specs(db: DatabaseManager) -> list[ConceptSpec]:
    """標準テーマ辞書 + ユーザー追加カスタムカテゴリを統合して返す。"""
    specs: list[ConceptSpec] = list(DEFAULT_CONCEPT_CATALOG)
    existing_names = {s.name for s in specs}

    prefix = config.AI_FOLDER_PREFIX
    for custom in db.get_custom_categories_with_prompts():
        raw_name = custom["name"].strip()
        if not raw_name:
            continue
        custom_prompt = custom.get("prompt")
        # 過去バグで移動先フォルダ名（_AI_...）がプロンプト無しで自動記録された残骸は除外する
        if prefix and raw_name.startswith(prefix) and not custom_prompt:
            continue
        name = raw_name[len(prefix):].strip() if (prefix and raw_name.startswith(prefix)) else raw_name
        if not name:
            continue
        prompts = (
            (custom_prompt, f"a photo of {custom_prompt}")
            if custom_prompt
            else (f"a photo of {name}", name)
        )
        if name in existing_names:
            # 既存辞書名にユーザーがカスタムプロンプトを上書きした場合
            if custom_prompt:
                specs = [
                    ConceptSpec(name, prompts, source="custom") if s.name == name else s
                    for s in specs
                ]
        else:
            specs.append(ConceptSpec(name, prompts, source="custom"))
            existing_names.add(name)
    return specs


def _discover_unknown_clusters(
    embeddings: np.ndarray,
    unmatched_indices: list[int],
    min_cluster_size: int,
    max_clusters: int = 8,
) -> tuple[list[dict], list[int]]:
    """
    標準辞書に当てはまらなかった写真群から、視覚的に似ているまとまりを自動発掘する。
    """
    n = len(unmatched_indices)
    if n < max(6, min_cluster_size * 2):
        return [], unmatched_indices

    from sklearn.cluster import MiniBatchKMeans

    sub = embeddings[unmatched_indices]
    k = min(max(3, n // max(min_cluster_size * 2, 12)), 20)
    k = min(k, n - 1)
    if k < 2:
        return [], unmatched_indices

    km = MiniBatchKMeans(n_clusters=k, random_state=42, batch_size=min(256, n), n_init=3)
    labels = km.fit_predict(sub)

    clusters: list[dict] = []
    consumed: set[int] = set()
    for cid in range(k):
        member_local = np.flatnonzero(labels == cid)
        if member_local.size < min_cluster_size:
            continue
        vecs = sub[member_local]
        centroid = vecs.mean(axis=0)
        norm = float(np.linalg.norm(centroid))
        if norm < 1e-12:
            continue
        centroid /= norm
        sims = vecs @ centroid
        mean_sim = float(sims.mean())
        # バラバラな寄せ集めを除外し、視覚的な凝集度が高いまとまりだけ提案する
        if mean_sim < 0.72:
            continue
        order = np.argsort(-sims)
        ordered_global = [unmatched_indices[int(member_local[o])] for o in order]
        clusters.append(
            {
                "mean_similarity": round(mean_sim, 3),
                "indices": ordered_global,
                "scores": [float(sims[o]) for o in order],
            }
        )
        consumed.update(ordered_global)

    clusters.sort(key=lambda c: len(c["indices"]), reverse=True)
    clusters = clusters[:max_clusters]
    kept_set = {idx for c in clusters for idx in c["indices"]}
    remaining = [idx for idx in unmatched_indices if idx not in kept_set]
    return clusters, remaining


def discover_categories(
    db: DatabaseManager,
    min_score: float = 0.22,
    min_category_count: int = 5,
    include_unknown_clusters: bool = True,
    only_unsorted: bool = False,
    max_preview_items: int = 12,
    engine: Optional[OnnxClipEngine] = None,
    include_videos: bool = False,
) -> dict:
    """
    保存済み CLIP ベクトルからカテゴリーフォルダ候補を自動発見して返す。
    全件再分類は行列積のみのため、26,490 枚でも 0.2 秒以内で応答する。
    """
    clip = engine or _engine
    embed_stats = db.get_embedding_stats(MODEL_ID, include_videos=include_videos)
    raw_rows = db.load_embeddings_raw(
        MODEL_ID, only_unsorted=only_unsorted, include_videos=include_videos
    )
    specs = _build_concept_specs(db)

    if not raw_rows:
        return {
            "embedding_stats": embed_stats,
            "analyzed_count": 0,
            "categories": [],
            "unclassified_count": 0,
            "unclassified_ids": [],
            "unclassified_items": [],
            "available_concepts": [{"name": s.name, "source": s.source} for s in specs],
            "destination_default": default_destination(db),
            "ai_folder_prefix": config.AI_FOLDER_PREFIX,
        }

    # (N, 512) 埋め込み行列を復元
    vecs = [np.frombuffer(r[7], dtype=np.float32) for r in raw_rows]
    matrix = np.vstack(vecs)
    n_files = matrix.shape[0]

    # 全コンセプトの平均テキスト埋め込みを計算 (C, 512)
    all_prompts: list[str] = []
    slices: list[tuple[int, int]] = []
    for spec in specs:
        start = len(all_prompts)
        all_prompts.extend(spec.prompts)
        slices.append((start, len(all_prompts)))

    prompt_embeds = clip.encode_texts(all_prompts)
    concept_vecs = []
    for start, end in slices:
        v = prompt_embeds[start:end].mean(axis=0)
        v = v / max(float(np.linalg.norm(v)), 1e-12)
        concept_vecs.append(v)
    concept_matrix = np.stack(concept_vecs, axis=0)  # (C, 512)

    # コサイン類似度行列 (N, C)
    sims = matrix @ concept_matrix.T

    # スクリーンショット等の明確なファイル名ルール補正
    screenshot_idx = next((i for i, s in enumerate(specs) if s.name == "スクリーンショット"), None)
    if screenshot_idx is not None:
        for i, row in enumerate(raw_rows):
            filename = row[2] or ""
            if _SCREENSHOT_RE.search(filename):
                sims[i, screenshot_idx] += 0.08

    best_idx = np.argmax(sims, axis=1)
    best_scores = sims[np.arange(n_files), best_idx]

    # 確信度しきい値を超えたものをコンセプトごとにまとめる
    buckets: dict[int, list[tuple[int, float]]] = {}
    unmatched_indices: list[int] = []
    for i in range(n_files):
        sc = float(best_scores[i])
        if sc >= min_score:
            cidx = int(best_idx[i])
            buckets.setdefault(cidx, []).append((i, sc))
        else:
            unmatched_indices.append(i)

    categories: list[dict] = []
    for cidx, entries in buckets.items():
        spec = specs[cidx]
        # 枚数が min_category_count 未満のテーマは自動フォルダ化せず未分類側へ戻す
        # （ただしユーザーが明示追加したカスタムカテゴリは 1 件から表示する）
        effective_min = 1 if spec.source == "custom" else min_category_count
        if len(entries) < effective_min:
            unmatched_indices.extend(idx for idx, _ in entries)
            continue

        entries.sort(key=lambda pair: pair[1], reverse=True)
        file_ids = [raw_rows[idx][0] for idx, _ in entries]
        scores = [score for _, score in entries]
        preview_items = [
            {
                "id": raw_rows[idx][0],
                "filename": raw_rows[idx][2],
                "path": raw_rows[idx][1],
                "score": round(score, 3),
            }
            for idx, score in entries[:max_preview_items]
        ]
        categories.append(
            {
                "id": f"concept:{spec.name}",
                "name": spec.name,
                "source": spec.source,
                "count": len(file_ids),
                "avg_score": round(float(np.mean(scores)), 3),
                "min_score": round(float(np.min(scores)), 3),
                "max_score": round(float(np.max(scores)), 3),
                "file_ids": file_ids,
                "items": preview_items,
            }
        )

    categories.sort(key=lambda c: c["count"], reverse=True)

    # 辞書に当てはまらなかった写真から未知の視覚クラスターを発掘
    if include_unknown_clusters and unmatched_indices:
        clusters, unmatched_indices = _discover_unknown_clusters(
            matrix, unmatched_indices, min_cluster_size=max(5, min_category_count)
        )
        first = last_folder_number(db, "未命名グループ") + 1
        for rank, cl in enumerate(clusters, start=first):
            c_indices = cl["indices"]
            c_scores = cl["scores"]
            file_ids = [raw_rows[idx][0] for idx in c_indices]
            preview_items = [
                {
                    "id": raw_rows[idx][0],
                    "filename": raw_rows[idx][2],
                    "path": raw_rows[idx][1],
                    "score": round(sc, 3),
                }
                for idx, sc in zip(c_indices[:max_preview_items], c_scores[:max_preview_items])
            ]
            categories.append(
                {
                    # 中心にいちばん近い写真の番号を使う。順番の番号だと、移したあとに別の組が
                    # 同じ番号になり、画面で付けた名前まで受け継いでしまう
                    "id": f"cluster:{file_ids[0]}",
                    "name": f"未命名グループ_{rank:02d}",
                    "source": "cluster",
                    "count": len(file_ids),
                    "avg_score": cl["mean_similarity"],
                    "min_score": round(float(min(c_scores)), 3),
                    "max_score": round(float(max(c_scores)), 3),
                    "file_ids": file_ids,
                    "items": preview_items,
                }
            )

    unclassified_ids = [raw_rows[idx][0] for idx in unmatched_indices]
    unclassified_items = [
        {
            "id": raw_rows[idx][0],
            "filename": raw_rows[idx][2],
            "path": raw_rows[idx][1],
            "score": round(float(best_scores[idx]), 3),
        }
        for idx in unmatched_indices[:max_preview_items]
    ]

    return {
        "embedding_stats": embed_stats,
        "analyzed_count": n_files,
        "categories": categories,
        "unclassified_count": len(unclassified_ids),
        "unclassified_ids": unclassified_ids,
        "unclassified_items": unclassified_items,
        "available_concepts": [{"name": s.name, "source": s.source} for s in specs],
        "destination_default": default_destination(db),
        "ai_folder_prefix": config.AI_FOLDER_PREFIX,
    }
