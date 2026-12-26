"""
AI 自動カテゴリー: 見た目の近い写真をまとめる。同じ出来事・同じ場所の写真は、まとまりやすくする。
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from .context import PhotoContext

#: まとめる組の数の上限。これより細かくしても、画面で見きれない
_MAX_GROUPS = 200
#: 出来事と場所の効かせ方。もとのフォルダ分けと比べて、そろい具合がいちばん良かった値
_EVENT_WEIGHT = 0.8
_PLACE_WEIGHT = 0.4
#: 中心に近い写真の割合がこれより少ない組は、違う種類の写真が混ざっているので、2 つに分け直す
_MOSTLY_ALIKE = 0.8
#: 出来事・場所の印に使う数の個数と、同じ場所とみなす升目の大きさ（度。約 1 km）
_MARK_DIM = 64
_PLACE_DEG = 0.01


def _marks(keys: list[Optional[tuple[int, ...]]]) -> np.ndarray:
    """同じ鍵の写真に同じ印（向き）を付ける。鍵が違えば、ほぼ直角になる。鍵が無ければ 0。"""
    made: dict[tuple[int, ...], np.ndarray] = {}
    result = np.zeros((len(keys), _MARK_DIM), dtype=np.float32)
    for i, key in enumerate(keys):
        if key is None:
            continue
        if key not in made:
            mark = np.random.default_rng([part & 0xFFFFFFFF for part in key]).normal(size=_MARK_DIM)
            made[key] = (mark / np.linalg.norm(mark)).astype(np.float32)
        result[i] = made[key]
    return result


def _with_context(vectors: np.ndarray, context: PhotoContext) -> np.ndarray:
    events = [None if np.isnan(taken) else (int(event),) for taken, event in zip(context.taken, context.event)]
    places = [
        None if np.isnan(lat) else (round(lat / _PLACE_DEG), round(lon / _PLACE_DEG))
        for lat, lon in zip(context.lat, context.lon)
    ]
    return np.hstack([vectors, _EVENT_WEIGHT * _marks(events), _PLACE_WEIGHT * _marks(places)])


def group_photos(
    vectors: np.ndarray,
    context: Optional[PhotoContext],
    *,
    photos_per_group: int,
    min_similarity: float,
    min_count: int,
) -> list[list[tuple[int, float]]]:
    """
    写真をまとめ、組ごとに（写真の番号, 組の中心との近さ）を近い順に返す。枚数の多い組が先。

    photos_per_group: 1 組に入る枚数のめやす。小さいほど細かく分かれる
    min_similarity: 組の中心にこれ以上近い写真だけを残す
    context: 渡すと、同じ出来事・同じ場所の写真をまとまりやすくする
    """
    count = len(vectors)
    if count < max(2, min_count):
        return []

    from sklearn.cluster import KMeans, MiniBatchKMeans

    clusters = min(max(1, round(count / photos_per_group)), _MAX_GROUPS, count)
    # 写真が多いときは、少しずつ見て速くまとめる
    method = MiniBatchKMeans if count > 5000 else KMeans
    points = vectors if context is None else _with_context(vectors, context)
    labels = method(n_clusters=clusters, random_state=42, n_init=2).fit_predict(points)

    smallest = max(1, min_count)
    waiting = [np.flatnonzero(labels == number) for number in range(clusters)]
    groups = []
    while waiting:
        members = waiting.pop()
        if len(members) < smallest:
            continue
        center = vectors[members].mean(axis=0)
        sims = vectors[members] @ (center / max(float(np.linalg.norm(center)), 1e-12))
        order = [int(i) for i in np.argsort(-sims) if sims[i] >= min_similarity]
        if len(order) < len(members) * _MOSTLY_ALIKE and len(members) >= 2 * smallest:
            half = KMeans(n_clusters=2, random_state=42, n_init=2).fit_predict(vectors[members])
            if 0 < half.sum() < len(members):
                waiting += [members[half == 0], members[half == 1]]
                continue
        if len(order) >= smallest:
            groups.append([(int(members[i]), float(sims[i])) for i in order])
    groups.sort(key=lambda group: (-len(group), group[0][0]))
    return groups
