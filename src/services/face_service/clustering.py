"""人物（顔）: 顔の特徴ベクトルを人物ごとにまとめる（クラスタリング）。

組み分けの決まり（2026-12-26 に、実際の写真 12,517 顔で比べて決めた）:
  - 組を作るのは、はっきり写った顔だけ。後頭部・料理・イラストなどを顔と見なしたものは特徴が
    互いに似てしまい、「顔でないものの組」を作るため
  - 名前を付けた人の見本にするのは、利用者が認めた顔（名前を付けた・統合したときの顔）だけ。
    自動で付けた顔まで見本にすると、組み直すたびに別人が増えていく（実測: 5 回で 101 顔→582 顔）
  - 不鮮明な顔は、できあがった人にとてもよく似ているときだけ付け足す
  - 1 枚の写真に、同じ人は 1 回だけ
  - とてもよく似た組どうしを 1 人にまとめるのは、画面で入にしたときだけ（同じ写真に何度も一緒に写る組と、「別人」と答えた組は除く）
"""
from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

import numpy as np

from src.database import DatabaseManager
from src.database.people_merges import first_free_name
from src.utils import AI_PEOPLE_PREFIX, is_in_ai_folder

from .features import CLEAR_FACE_SCORE, FaceFeatures, center_of, load_features
from .models import FACE_MODEL_ID

logger = logging.getLogger(__name__)


@dataclass
class _Faces:
    """組み分けに使う顔のデータ。何番目の顔かで引く。"""

    ids: list[int]
    files: list[int]
    people: list[int | None]
    vectors: np.ndarray
    scores: np.ndarray
    areas: np.ndarray
    #: 「移動」で人物フォルダへ入れた写真の顔。その人の見本に使うだけで、組み直さない
    foldered: np.ndarray
    #: 前の回に、名前付きなどの人へ自動で付けた顔。見本には使わない
    auto_joined: np.ndarray
    #: 似ている度合いの基準。使う AI によって変わる
    limits: FaceFeatures

    def is_clear(self, idx: int) -> bool:
        return bool(self.scores[idx] >= CLEAR_FACE_SCORE)

    def by_quality(self, indices: list[int]) -> list[int]:
        return sorted(indices, key=lambda i: (self.scores[i], self.areas[i]), reverse=True)


def _load_faces(db: DatabaseManager) -> _Faces | None:
    rows = db.load_all_faces(FACE_MODEL_ID, include_foldered=True)
    foldered = np.array([is_in_ai_folder(r[2], AI_PEOPLE_PREFIX) for r in rows], dtype=bool)
    if foldered.all():
        return None
    features = load_features(db, rows)
    return _Faces(
        ids=[int(r[0]) for r in rows],
        files=[int(r[1]) for r in rows],
        people=[r[10] for r in rows],
        vectors=features.vectors,
        scores=np.array([float(r[8]) for r in rows]),
        areas=np.array([float(r[6]) * float(r[7]) for r in rows]),
        foldered=foldered,
        auto_joined=np.array([bool(r[12]) for r in rows], dtype=bool),
        limits=features,
    )


def often_together(count: int, photos_a: int, photos_b: int) -> bool:
    """
    一緒に写っている枚数から、別々の人と言えるか。

    鏡やコラージュで、同じ人が 1 枚に 2 回写ることがあるため、枚数の多い組は少しだけ見逃す。
    """
    return count > min(photos_a, photos_b) // 50


def _greedy_groups(matrix: np.ndarray, order: list[int], threshold: float) -> tuple[list[list[int]], np.ndarray]:
    """order の順に、いちばん近い組へ入れていく（近い組が無ければ新しい組）。組と、その中心を返す。"""
    members: list[list[int]] = []
    sums = np.zeros((max(1, len(order)), matrix.shape[1]), dtype=np.float32)
    centers = np.zeros_like(sums)
    for idx in order:
        v = matrix[idx]
        if members:
            sims = centers[:len(members)] @ v
            best = int(np.argmax(sims))
            if float(sims[best]) >= threshold:
                members[best].append(idx)
                sums[best] += v
                centers[best] = sums[best] / max(float(np.linalg.norm(sums[best])), 1e-12)
                continue
        sums[len(members)] = v
        centers[len(members)] = v
        members.append([idx])
    return members, centers[:len(members)]


def _person_centers(faces: _Faces, indices: list[int], threshold: float) -> list[np.ndarray]:
    """
    1 人の顔の中心。全体の中心に加えて、見た目のまとまりごとの中心も返す。

    統合した人は、メガネの有無や年齢で顔がいくつかに分かれている。全体の中心だけだと、
    枚数の少ない側の新しい写真が、その人に入らない。
    """
    clear = [i for i in indices if faces.is_clear(i)] or indices
    centers = [center_of(faces.vectors[clear])]
    members, group_centers = _greedy_groups(faces.vectors, clear, threshold)
    if len(members) > 1:
        centers += [group_centers[k] for k, group in enumerate(members) if len(group) >= 3]
    return centers


def _needed_similarity(faces: _Faces, idx: int, threshold: float) -> float:
    return threshold if faces.is_clear(idx) else max(threshold, faces.limits.unclear)


def _release_auto_joined(faces: _Faces, kept_ids: set[int]) -> list[int]:
    """
    前の回に自動で付けた顔を外して、もう一度判定できるようにする。外した顔を返す。

    人物フォルダへ移した写真と、認めた顔が 1 つも残っていない人の写真は、判定し直せないのでそのままにする。
    """
    confirmed = {pid for pid, auto in zip(faces.people, faces.auto_joined) if not auto}
    released = [
        i for i, pid in enumerate(faces.people)
        if faces.auto_joined[i] and pid in kept_ids and pid in confirmed and not faces.foldered[i]
    ]
    for i in released:
        faces.people[i] = None
    return released


def _join_kept_people(faces: _Faces, kept_ids: set[int], threshold: float) -> dict[int, int]:
    """新しい顔のうち、残しておく人（名前付きなど）によく似たものを、その人に付ける。{顔: 人}"""
    members: dict[int, list[int]] = defaultdict(list)
    for idx, person_id in enumerate(faces.people):
        if person_id in kept_ids:
            members[person_id].append(idx)
    samples = {pid: [i for i in indices if not faces.auto_joined[i]] for pid, indices in members.items()}
    samples = {pid: indices for pid, indices in samples.items() if indices}
    if not samples:
        return {}
    owners: list[int] = []
    centers: list[np.ndarray] = []
    for person_id in sorted(samples):
        for center in _person_centers(faces, samples[person_id], threshold):
            owners.append(person_id)
            centers.append(center)
    matrix = np.stack(centers)

    present = {(faces.files[i], pid) for pid, indices in members.items() for i in indices}
    found = []
    for idx, person_id in enumerate(faces.people):
        if person_id in kept_ids or faces.foldered[idx]:
            continue
        sims = matrix @ faces.vectors[idx]
        best = int(np.argmax(sims))
        if float(sims[best]) >= _needed_similarity(faces, idx, threshold):
            found.append((float(sims[best]), idx, owners[best]))
    joined: dict[int, int] = {}
    for _sim, idx, person_id in sorted(found, reverse=True):
        if (faces.files[idx], person_id) not in present:
            present.add((faces.files[idx], person_id))
            joined[idx] = person_id
    return joined


def _nearest(faces: _Faces, indices: list[int], centers: np.ndarray, threshold: float) -> list[list[int]]:
    """それぞれの顔を、いちばん近い組へ入れる。1 枚の写真に同じ人が 2 回出たら、似ているほうだけ残す。"""
    best: dict[tuple[int, int], tuple[float, int]] = {}
    for idx in indices:
        sims = centers @ faces.vectors[idx]
        k = int(np.argmax(sims))
        sim = float(sims[k])
        key = (k, faces.files[idx])
        if sim >= _needed_similarity(faces, idx, threshold) and (key not in best or sim > best[key][0]):
            best[key] = (sim, idx)
    groups: list[list[int]] = [[] for _ in range(len(centers))]
    for (k, _file_id), (_sim, idx) in best.items():
        groups[k].append(idx)
    return groups


def _centers(faces: _Faces, groups: list[list[int]]) -> np.ndarray:
    return np.stack([center_of(faces.vectors[g]) for g in groups])


def _merge_similar_groups(
    faces: _Faces, groups: list[list[int]], different: list[tuple[int, int]]
) -> list[list[int]]:
    """とてもよく似た組どうしを、似ている順に 1 つにまとめる。まとめると中心が動くので、無くなるまで繰り返す。"""
    owner = {faces.ids[i]: k for k, group in enumerate(groups) for i in group}
    apart = {frozenset((owner[a], owner[b])) for a, b in different if a in owner and b in owner}
    alive = {k: list(group) for k, group in enumerate(groups)}
    photos = {k: {faces.files[i] for i in group} for k, group in alive.items()}
    while True:
        keys = sorted(alive)
        if len(keys) < 2:
            break
        centers = _centers(faces, [alive[k] for k in keys])
        similarity = np.triu(centers @ centers.T, 1)
        pairs = np.argwhere(similarity >= faces.limits.auto_merge)
        touched: set[int] = set()
        for i, j in sorted(pairs.tolist(), key=lambda p: -similarity[p[0], p[1]]):
            a, b = keys[i], keys[j]
            if a in touched or b in touched or frozenset((a, b)) in apart:
                continue
            if often_together(len(photos[a] & photos[b]), len(photos[a]), len(photos[b])):
                continue
            alive[a] += alive.pop(b)
            photos[a] |= photos.pop(b)
            apart = {frozenset(a if k == b else k for k in pair) for pair in apart}
            touched |= {a, b}
        if not touched:
            break
    return list(alive.values())


def _new_groups(
    faces: _Faces, pool: list[int], threshold: float, merge_similar: bool, different: list[tuple[int, int]]
) -> list[list[int]]:
    """まだ誰のものでもない顔を、人ごとの組にする。"""
    clear = [i for i in faces.by_quality(pool) if faces.is_clear(i)]
    if not clear:
        return []
    _members, centers = _greedy_groups(faces.vectors, clear, threshold)
    # 確定した中心へ各顔を入れ直し、入れる順番によるブレを抑える
    for _ in range(2):
        groups = [g for g in _nearest(faces, clear, centers, threshold) if g]
        centers = _centers(faces, groups)
    if merge_similar:
        single = [g for g in groups if len(g) == 1]
        groups = _merge_similar_groups(faces, [g for g in groups if len(g) > 1], different) + single
        centers = _centers(faces, groups)

    unclear = [i for i in pool if not faces.is_clear(i)]
    taken = [{faces.files[i] for i in group} for group in groups]
    for k, extra in enumerate(_nearest(faces, unclear, centers, threshold)):
        groups[k] += [i for i in extra if faces.files[i] not in taken[k]]
    return groups


def cluster_faces(
    db: DatabaseManager,
    similarity_threshold: Optional[float] = None,
    min_faces: int = 2,
    merge_similar: bool = False,
) -> dict:
    """
    保存済みの全顔ベクトルを人物ごとに組み分ける。

    名前を付けた人・非表示の人・統合した人・フォルダを作った人は組み直さず、
    新しい顔が十分似ていれば、その人へ自動で付ける。
    similarity_threshold を省くと、使っている AI に合うおすすめの値にする。
    """
    faces = _load_faces(db)
    if faces is None:
        return {"total_faces": 0, "people_count": 0, "clustered_faces": 0, "unassigned_faces": 0}

    threshold = faces.limits.recommended if similarity_threshold is None else similarity_threshold
    kept_people = db.get_named_people()
    kept_ids = {p["id"] for p in kept_people}
    released = _release_auto_joined(faces, kept_ids)
    joined = _join_kept_people(faces, kept_ids, threshold)
    pool = [
        i for i, pid in enumerate(faces.people)
        if pid not in kept_ids and i not in joined and not faces.foldered[i]
    ]
    groups = _new_groups(faces, pool, threshold, merge_similar, db.get_different_faces())
    groups = sorted((g for g in groups if len(g) >= max(1, min_faces)), key=len, reverse=True)

    used_names = {p["name"] for p in kept_people} | db.get_person_folder_names()
    payload: list[tuple[str, int, list[int]]] = []
    for group in groups:
        # 代表の顔: はっきり大きく写ったものを優先
        cover = max(group, key=lambda i: faces.scores[i] * 0.7 + min(0.3, faces.areas[i] * 3.0))
        name = first_free_name(used_names)
        used_names.add(name)
        payload.append((name, faces.ids[cover], [faces.ids[i] for i in group]))
    db.replace_unnamed_people_and_assign(
        payload,
        [(pid, faces.ids[i]) for i, pid in joined.items()],
        released_faces=[faces.ids[i] for i in released],
    )

    total = len(faces.ids) - int(faces.foldered.sum())
    already = sum(1 for i, pid in enumerate(faces.people) if pid in kept_ids and not faces.foldered[i])
    clustered = already + len(joined) + sum(len(g) for g in groups)
    return {
        "total_faces": total,
        "people_count": len(db.list_people_summary(include_ignored=False)),
        "clustered_faces": clustered,
        "unassigned_faces": max(0, total - clustered),
    }
