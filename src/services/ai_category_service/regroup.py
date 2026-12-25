"""AI 自動カテゴリー: 指定された写真（未分類の写真）だけを、条件を変えてまとめ直す。"""
from __future__ import annotations

import numpy as np

from src.database import DatabaseManager

from .clip_engine import MODEL_ID
from .moves import last_folder_number

#: まとめる組の数の上限。これより細かくしても、画面で見きれない
_MAX_GROUPS = 200


def _preview(row: tuple, score: float) -> dict:
    return {"id": row[0], "filename": row[2], "path": row[1], "score": round(score, 3)}


def _result(categories: list[dict], left_over: list[tuple], max_preview_items: int) -> dict:
    return {
        "categories": categories,
        "remaining_count": len(left_over),
        "remaining_items": [_preview(row, 0.0) for row in left_over[:max_preview_items]],
    }


def regroup_photos(
    db: DatabaseManager,
    file_ids: list[int],
    photos_per_group: int = 30,
    min_similarity: float = 0.8,
    min_count: int = 5,
    max_preview_items: int = 10,
) -> dict:
    """
    file_ids の写真だけを、見た目の近いものどうしにまとめる（写真も記録も変えない）。

    photos_per_group: 1 組に入る枚数のめやす。小さいほど細かく分かれる
    min_similarity: 組の中心にこれ以上近い写真だけを残す。外れた写真は未分類のまま
    """
    wanted = set(file_ids)
    rows = [row for row in db.load_embeddings_raw(MODEL_ID, include_videos=True) if row[0] in wanted]
    if len(rows) < max(2, min_count):
        return _result([], rows, max_preview_items)

    from sklearn.cluster import KMeans

    matrix = np.vstack([np.frombuffer(row[7], dtype=np.float32) for row in rows])
    n_groups = min(max(1, round(len(rows) / photos_per_group)), _MAX_GROUPS, len(rows))
    labels = KMeans(n_clusters=n_groups, random_state=42, n_init=2).fit_predict(matrix)

    found = []
    for label in range(n_groups):
        members = np.flatnonzero(labels == label)
        center = matrix[members].mean(axis=0)
        sims = matrix[members] @ (center / max(float(np.linalg.norm(center)), 1e-12))
        order = [int(i) for i in np.argsort(-sims) if sims[i] >= min_similarity]
        if len(order) >= max(1, min_count):
            found.append([(rows[members[i]], float(sims[i])) for i in order])
    found.sort(key=len, reverse=True)

    categories = []
    for rank, group in enumerate(found, start=last_folder_number(db, "まとめ直し") + 1):
        scores = [score for _row, score in group]
        categories.append({
            # 中心にいちばん近い写真の番号を使う。順番の番号だと、移したあとに別の組が同じ番号になる
            "id": f"regroup:{group[0][0][0]}",
            "name": f"まとめ直し_{rank:02d}",
            "source": "regroup",
            "count": len(group),
            "avg_score": round(float(np.mean(scores)), 3),
            "min_score": round(scores[-1], 3),
            "max_score": round(scores[0], 3),
            "file_ids": [row[0] for row, _score in group],
            "items": [_preview(row, score) for row, score in group[:max_preview_items]],
        })
    grouped = {fid for cat in categories for fid in cat["file_ids"]}
    return _result(categories, [row for row in rows if row[0] not in grouped], max_preview_items)
