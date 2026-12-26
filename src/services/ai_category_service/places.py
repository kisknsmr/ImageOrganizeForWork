"""AI 自動カテゴリー: よく行く場所を見つけて、名前を付けられるようにする。"""
from __future__ import annotations

from datetime import date
from typing import Optional

import numpy as np

from src.database import DatabaseManager

from .area_names import area_names
from .clip_engine import MODEL_ID
from .context import PhotoContext, build_context, distance_m

#: 中心からこの距離までを、同じ場所とみなす
PLACE_RADIUS_M = 300.0
#: これより多くの日に通った場所を「よく行く場所」として出す
_MIN_DAYS = 3
_MIN_PHOTOS = 5
_MAX_PLACES = 60
#: 中心を探すための升目（度。約 170 m）
_CELL_DEG = 0.0015


def at_place(context: PhotoContext, center: tuple[float, float]) -> np.ndarray:
    """その場所で撮った写真か（写真ごとの True / False）"""
    return np.nan_to_num(distance_m(context.lat, context.lon, center), nan=np.inf) <= PLACE_RADIUS_M


def _days(context: PhotoContext) -> np.ndarray:
    """撮った日の番号。日時が分からない写真は -1。"""
    return np.array([-1 if np.isnan(t) else date.fromtimestamp(t).toordinal() for t in context.taken])


def _frequent_centers(context: PhotoContext, days: np.ndarray, taken: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """
    よく通った場所の中心。通った日の多い升目から順に、まわりをひとまとめにして取り除いていく。

    taken: もう名前が付いている場所。その範囲は探さない
    """
    free = context.located & (days >= 0)
    for center in taken:
        free &= ~at_place(context, center)
    seen = np.flatnonzero(free)
    if seen.size == 0:
        return []
    cells = np.round(np.column_stack([context.lat[seen], context.lon[seen]]) / _CELL_DEG).astype(np.int64)
    spots, spot_of = np.unique(cells, axis=0, return_inverse=True)
    visits = np.unique(np.column_stack([spot_of.ravel(), days[seen]]), axis=0)
    visit_days = np.bincount(visits[:, 0], minlength=len(spots))

    centers = []
    for spot in np.argsort(-visit_days, kind="stable"):
        if visit_days[spot] < 2 or len(centers) >= _MAX_PLACES:
            break
        around = free & at_place(context, tuple(spots[spot] * _CELL_DEG))
        if not around.any():
            continue
        center = (float(np.median(context.lat[around])), float(np.median(context.lon[around])))
        here = free & at_place(context, center)
        free &= ~(here | around)
        if here.sum() >= _MIN_PHOTOS and len(np.unique(days[here])) >= _MIN_DAYS:
            centers.append(center)
    return centers


def list_places(db: DatabaseManager, include_videos: bool = False, max_preview_items: int = 6) -> dict:
    """名前を付けた場所と、よく行く場所（通った日の多い順）。写真も記録も変えない。"""
    photos = db.load_sorting_photos(MODEL_ID, include_videos=include_videos)
    context = build_context(photos)
    days = _days(context)
    named = db.list_named_places()
    centers: list[tuple[Optional[dict], tuple[float, float]]] = [(p, (p["lat"], p["lon"])) for p in named]
    centers += [(None, center) for center in _frequent_centers(context, days, [c for _, c in centers])]
    areas = area_names(np.array([c[0] for _, c in centers]), np.array([c[1] for _, c in centers]))

    places = []
    for (saved, center), area in zip(centers, areas):
        here = np.flatnonzero(at_place(context, center))
        known_days = np.unique(days[here][days[here] >= 0])
        unsorted = [int(i) for i in here if photos[i].is_target]
        # まだ分けていない写真から先に見せる
        order = unsorted + [int(i) for i in here if not photos[i].is_target]
        step = max(1, len(order) // max_preview_items)
        places.append({
            "id": saved["id"] if saved else None,
            "name": saved["name"] if saved else None,
            "lat": center[0],
            "lon": center[1],
            "area": area,
            "days": int(known_days.size),
            "count": int(here.size),
            "unsorted_count": len(unsorted),
            "first_day": date.fromordinal(int(known_days[0])).isoformat() if known_days.size else None,
            "last_day": date.fromordinal(int(known_days[-1])).isoformat() if known_days.size else None,
            "file_ids": [photos[i].id for i in order],
            "items": [
                {"id": photos[i].id, "filename": photos[i].filename, "path": photos[i].path, "score": 0.0}
                for i in order[::step][:max_preview_items]
            ],
        })
    places.sort(key=lambda p: (p["name"] is None, -p["days"]))
    return {
        "places": places,
        "located_count": int((context.located & ~context.borrowed).sum()),
        "borrowed_count": int(context.borrowed.sum()),
        "photo_count": len(photos),
        "unread_count": db.get_exif_scan_stats(include_videos=include_videos)["pending"],
    }
