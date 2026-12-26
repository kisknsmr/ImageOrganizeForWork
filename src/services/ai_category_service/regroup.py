"""AI 自動カテゴリー: 指定された写真（未分類の写真）だけを、条件を変えてまとめ直す。"""
from __future__ import annotations

import numpy as np

from src.database import DatabaseManager
from src.database.embeddings import SortingPhoto

from .clip_engine import MODEL_ID
from .context import build_context
from .grouping import group_photos
from .moves import last_folder_number
from .naming import NameBook, describe_group


def _preview(photo: SortingPhoto, score: float) -> dict:
    return {"id": photo.id, "filename": photo.filename, "path": photo.path, "score": round(score, 3)}


def regroup_photos(
    db: DatabaseManager,
    file_ids: list[int],
    photos_per_group: int = 30,
    min_similarity: float = 0.8,
    min_count: int = 5,
    max_preview_items: int = 10,
) -> dict:
    """
    file_ids の写真だけを、見た目・出来事・場所の近いものどうしにまとめる（写真も記録も変えない）。

    photos_per_group: 1 組に入る枚数のめやす。小さいほど細かく分かれる
    min_similarity: 組の中心にこれ以上近い写真だけを残す。外れた写真は未分類のまま
    """
    photos = db.load_sorting_photos(MODEL_ID, include_videos=True)
    context = build_context(photos)
    wanted = set(file_ids)
    chosen = np.array([i for i, photo in enumerate(photos) if photo.is_target and photo.id in wanted], dtype=np.int64)
    groups = []
    if chosen.size:
        vectors = np.vstack([np.frombuffer(photos[i].vector, dtype=np.float32) for i in chosen])
        groups = group_photos(vectors, context.take(chosen), photos_per_group=photos_per_group,
                              min_similarity=min_similarity, min_count=min_count)

    book = NameBook(photos)
    number = last_folder_number(db, "まとめ直し")
    categories = []
    for group in groups:
        members = [int(chosen[i]) for i, _score in group]
        scores = [score for _i, score in group]
        name, clues = describe_group(photos, context, members, db.get_setting("root_path"))
        if not name:
            number += 1
        categories.append({
            # 中心にいちばん近い写真の番号を使う。順番の番号だと、移したあとに別の組が同じ番号になる
            "id": f"regroup:{photos[members[0]].id}",
            "name": book.unique(name) if name else f"まとめ直し_{number:02d}",
            "source": "regroup",
            "clues": clues,
            "count": len(group),
            "avg_score": round(float(np.mean(scores)), 3),
            "min_score": round(scores[-1], 3),
            "max_score": round(scores[0], 3),
            "file_ids": [photos[i].id for i in members],
            "items": [_preview(photos[i], score) for i, score in zip(members, scores)][:max_preview_items],
        })
    grouped = {fid for cat in categories for fid in cat["file_ids"]}
    left_over = [photos[i] for i in chosen if photos[i].id not in grouped]
    return {
        "categories": categories,
        "remaining_count": len(left_over),
        "remaining_items": [_preview(photo, 0.0) for photo in left_over[:max_preview_items]],
    }
