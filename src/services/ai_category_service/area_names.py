"""
AI 自動カテゴリー: 写真の位置から地名（市区町村の名前）を引く。

地名の一覧はアプリの中に持っていて、写真の位置を外へ送らない。
一覧は GeoNames（https://www.geonames.org/ 、CC BY 4.0）から tools/build_area_names.py で作ったもの。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

_DATA = Path(__file__).resolve().parents[2] / "data" / "area_names.npz"
_EARTH_KM = 6371.0
#: いちばん近い町がこれより遠ければ、海や山の中とみなして名前を付けない
_MAX_KM = 40.0


@lru_cache(maxsize=1)
def _towns():
    """町の位置から近いものを探す道具と、町ごとの地名。最初の 1 回だけ読む。"""
    from sklearn.neighbors import BallTree

    with np.load(_DATA) as data:
        spots = np.radians(np.column_stack([data["lat"], data["lon"]]) / 1000.0)
        names = data["names"].tobytes().decode("utf-8").split("\n")
        return BallTree(spots, metric="haversine"), data["area"].copy(), names


def area_names(lat: np.ndarray, lon: np.ndarray) -> list[Optional[str]]:
    """位置ごとの地名。位置が無い（nan）か、近くに町が無ければ None。"""
    result: list[Optional[str]] = [None] * len(lat)
    known = np.flatnonzero(~np.isnan(lat) & ~np.isnan(lon))
    if known.size == 0:
        return result
    tree, area, names = _towns()
    distance, nearest = tree.query(np.radians(np.column_stack([lat[known], lon[known]])), k=1)
    for i, far, town in zip(known, distance[:, 0], nearest[:, 0]):
        if far * _EARTH_KM <= _MAX_KM:
            result[int(i)] = names[area[town]]
    return result
