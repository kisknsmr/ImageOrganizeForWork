"""クロス分類: GPS から地名を引く（Nominatim 逆ジオコーディング）と距離の計算。"""
from __future__ import annotations

import json
import logging
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from src.database import DatabaseManager
from src.services.callbacks import ProgressCallback, StatusCallback, StopPredicate
from src.services.organize_service import sanitize_folder_name

logger = logging.getLogger(__name__)


_NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"


_NOMINATIM_UA = "PhotoSortX/3.0 (local-photo-organizer)"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """2 地点の緯度経度から球面距離（km）を計算する。"""
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _extract_place_from_nominatim(data: dict) -> str:
    """OpenStreetMap Nominatim の応答 JSON から施設名（ゴルフ場等）または地名を短く抽出する。"""
    raw_name = str(data.get("name") or "").strip()
    addr = data.get("address") or {}
    # 明確な施設・レジャー名（ゴルフ場・公園・観光地・ホテル等）を最優先
    for key in ("leisure", "tourism", "resort", "amenity", "club", "sport"):
        v = str(addr.get(key) or "").strip()
        if v and not v.isdigit():
            return sanitize_folder_name(v)[:28]

    if raw_name and not raw_name.isdigit() and len(raw_name) >= 2:
        return sanitize_folder_name(raw_name)[:28]

    # 施設名が無ければ市区町村名へフォールバック
    for key in ("city", "town", "village", "ward", "county", "suburb", "province", "state"):
        v = str(addr.get(key) or "").strip()
        if v:
            return sanitize_folder_name(v)[:24]
    return ""


def _coord_keys(lat: float, lon: float) -> tuple[str, str]:
    return f"{lat:.3f}", f"{lon:.3f}"


def reverse_geocode_point(
    db: DatabaseManager,
    lat: float,
    lon: float,
    allow_online: bool = False,
) -> Optional[str]:
    """GPS 座標からキャッシュ済み（または任意で Nominatim）の地名・施設名を返す。"""
    lk, ok = _coord_keys(lat, lon)
    cached = db.get_cached_geocode(lk, ok)
    if cached is not None:
        return cached or None
    if not allow_online:
        return None

    params = urllib.parse.urlencode(
        {
            "format": "jsonv2",
            "lat": f"{lat:.5f}",
            "lon": f"{lon:.5f}",
            "zoom": "16",
            "accept-language": "ja",
            "addressdetails": "1",
        }
    )
    req = urllib.request.Request(
        f"{_NOMINATIM_URL}?{params}",
        headers={"User-Agent": _NOMINATIM_UA, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        place = _extract_place_from_nominatim(payload)
        raw_disp = str(payload.get("display_name") or "")[:200]
        db.save_cached_geocode(lk, ok, place, raw_disp)
        return place or None
    except Exception as exc:
        logger.warning("reverse_geocode_point failed (%s, %s): %s", lk, ok, exc)
        return None


def run_geocode_events_job(
    db: DatabaseManager,
    points: list[tuple[float, float]],
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
) -> dict:
    """
    未キャッシュの GPS 座標リストについて OpenStreetMap Nominatim から施設名・地名を取得し永続キャッシュする。
    OSM の利用規約（1 req/sec）を遵守して安全に実行する。
    """
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)

    unique_todo: list[tuple[float, float]] = []
    seen: set[tuple[str, str]] = set()
    for lat, lon in points:
        key = _coord_keys(lat, lon)
        if key in seen:
            continue
        seen.add(key)
        if db.get_cached_geocode(key[0], key[1]) is None:
            unique_todo.append((lat, lon))

    total = len(unique_todo)
    if total == 0:
        emit("すべての GPS 地点は場所名キャッシュ済みです")
        return {"resolved": 0, "total": 0, "stopped": False}

    resolved = 0
    stopped = False
    emit(f"GPS から場所名・施設名を取得開始: {total} 地点（OpenStreetMap）")
    prog(0, total)

    for idx, (lat, lon) in enumerate(unique_todo, start=1):
        if stop():
            stopped = True
            break
        place = reverse_geocode_point(db, lat, lon, allow_online=True)
        if place:
            resolved += 1
        prog(idx, total)
        emit(
            f"場所名を取得中: {place or '地名なし'}（{idx} / {total} 地点）"
        )
        if idx < total and not stop():
            time.sleep(1.05)

    if stopped:
        emit(f"場所名取得を中止しました（{resolved} 地点をキャッシュ済み）")
    else:
        emit(f"完了: {resolved} / {total} 地点の場所名を取得しました（次回からは即時表示）")
    return {"resolved": resolved, "total": total, "stopped": stopped}
