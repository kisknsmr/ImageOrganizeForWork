"""
AI 自動カテゴリー: 写真ごとの手がかり（いつ・どこで撮ったか、どの写真と同じ出来事か）。

位置の無い写真は、少し前か後に撮った写真の位置を借りる。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from src.database.embeddings import SortingPhoto

#: これより間があいたら、別の出来事とみなす
_EVENT_GAP_SEC = 4 * 3600
#: 位置を借りてよい、撮影時刻の差
_BORROW_SEC = 2 * 3600
#: 撮った時刻として当てにできるもの。ファイルの日付（mtime）は、コピーした日に変わることがある
_TRUSTED_TIME = ("exif", "filename")
_EARTH_M = 6_371_000.0


@dataclass
class PhotoContext:
    """写真の並びと同じ順の手がかり。分からないところは nan"""

    #: 撮影日時（秒）
    taken: np.ndarray
    #: 出来事の番号。同じ番号なら同じ出来事。日時が分からない写真は、1 枚ずつ別の番号
    event: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    #: 位置を、前後に撮った写真から借りたか
    borrowed: np.ndarray

    @property
    def located(self) -> np.ndarray:
        return ~np.isnan(self.lat)

    def take(self, index: np.ndarray) -> "PhotoContext":
        return PhotoContext(self.taken[index], self.event[index], self.lat[index], self.lon[index],
                            self.borrowed[index])


def distance_m(lat: np.ndarray, lon: np.ndarray, center: tuple[float, float]) -> np.ndarray:
    """中心からの距離（メートル）。数 km までの近さを比べるための計算。nan は nan のまま。"""
    east = np.radians(lon - center[1]) * np.cos(np.radians(center[0]))
    north = np.radians(lat - center[0])
    return np.hypot(east, north) * _EARTH_M


def _events(taken: np.ndarray) -> np.ndarray:
    """
    出来事の番号。最初の写真の時刻を番号に使う。

    順番の番号だと、写真を移すたびに変わり、同じ条件でも分かれ方が変わってしまう。
    """
    event = -1 - np.arange(len(taken), dtype=np.int64)
    order = np.argsort(taken)  # nan は最後に並ぶ
    order = order[: int((~np.isnan(taken)).sum())]
    if order.size:
        times = taken[order]
        starts = np.flatnonzero(np.r_[True, np.diff(times) > _EVENT_GAP_SEC])
        event[order] = np.repeat(times[starts].astype(np.int64), np.diff(np.r_[starts, order.size]))
    return event


def build_context(photos: Sequence[SortingPhoto]) -> PhotoContext:
    """データベースの記録から、写真ごとの手がかりを組み立てる。"""
    taken = np.array(
        [p.taken_at if p.taken_source in _TRUSTED_TIME and (p.taken_at or 0) > 0 else np.nan for p in photos],
        dtype=np.float64)
    lat = np.array([np.nan if p.lat is None else p.lat for p in photos], dtype=np.float64)
    lon = np.array([np.nan if p.lon is None else p.lon for p in photos], dtype=np.float64)
    # 位置が取れなかったカメラは 0,0 を書くことがある
    unusable = np.isnan(lat) | np.isnan(lon) | ((np.abs(lat) < 1e-6) & (np.abs(lon) < 1e-6))
    lat[unusable] = lon[unusable] = np.nan

    borrowed = np.zeros(len(photos), dtype=bool)
    lenders = np.flatnonzero(~unusable & ~np.isnan(taken))
    seekers = np.flatnonzero(unusable & ~np.isnan(taken))
    if lenders.size and seekers.size:
        lenders = lenders[np.argsort(taken[lenders])]
        times = taken[lenders]
        after = np.searchsorted(times, taken[seekers]).clip(0, lenders.size - 1)
        before = (after - 1).clip(0)
        gap_before, gap_after = np.abs(taken[seekers] - times[before]), np.abs(taken[seekers] - times[after])
        nearest = lenders[np.where(gap_before <= gap_after, before, after)]
        close = np.minimum(gap_before, gap_after) <= _BORROW_SEC
        lat[seekers[close]], lon[seekers[close]] = lat[nearest[close]], lon[nearest[close]]
        borrowed[seekers[close]] = True
    return PhotoContext(taken, _events(taken), lat, lon, borrowed)
