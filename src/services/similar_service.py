"""
見た目がよく似た写真（連写・撮り直し・別サイズの保存など）を組にするサービス。

pHash（明暗の並びを 64 個の点にしたもの）だけで比べると、別々の書類や別の画面のように、
並びが同じだけの写真まで似ていることになる。AI 解析の結果がある写真は、それで確かめる。
"""
from __future__ import annotations

from typing import Optional

import numpy as np

#: 並びが近い写真を、同じ場面と認める AI の類似度（1.0 = 同じ）。実際の写真を見比べて決めた値
SAME_SCENE = 0.90
#: 続けて撮った写真は、カメラが動いて並びが変わっていても、この類似度なら同じ場面と認める
SAME_BURST = 0.94
BURST_SECONDS = 10.0
#: 一度に比べる行数（全部を一度に計算すると、メモリを使いすぎる）
_BLOCK = 512


def group_similar(
    rows: list[tuple[int, str, Optional[float], Optional[bytes]]], distance: int
) -> tuple[list[list[int]], int]:
    """
    (id, phash, 撮影時刻, AI ベクトル) の一覧から、似た写真の ID の組を作る。

    distance は、並びの違いを何か所まで許すか。AI で確かめられる組は 2 倍まで許す。

    Returns:
        (groups, scanned) — scanned は実際に比べた枚数
    """
    ids, hashes, times, vectors = _to_arrays(rows)
    count = len(ids)
    visited = np.zeros(count, dtype=bool)
    groups: list[list[int]] = []
    for start in range(0, count, _BLOCK):
        stop = min(start + _BLOCK, count)
        similar = _compare(hashes, times, vectors, start, stop, distance)
        for seed in range(start, stop):
            if visited[seed]:
                continue
            # 前の写真との組み合わせは、前の写真の番で済んでいる
            members = seed + 1 + np.flatnonzero(similar[seed - start, seed - start + 1:] & ~visited[seed + 1:])
            if members.size:
                visited[seed] = True
                visited[members] = True
                groups.append([ids[seed], *(ids[i] for i in members)])
    return groups, count


def _to_arrays(rows):
    ids, hashes, times, raw = [], [], [], []
    for fid, phash, taken_at, vector in rows:
        try:
            hashes.append(int(phash, 16))
        except (TypeError, ValueError):
            continue
        ids.append(fid)
        times.append(np.nan if taken_at is None else taken_at)
        raw.append(vector)
    dim = max((len(v) for v in raw if v), default=0) // 4
    vectors = np.zeros((len(ids), dim), dtype=np.float32)
    for i, vector in enumerate(raw):
        if vector and len(vector) == dim * 4:
            vectors[i] = np.frombuffer(vector, dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    np.divide(vectors, norms, out=vectors, where=norms > 0)
    return ids, np.array(hashes, dtype=np.uint64), np.array(times, dtype=np.float64), vectors


def _compare(hashes, times, vectors, start: int, stop: int, distance: int) -> np.ndarray:
    """start〜stop 番目の写真と、start 番目以降の全写真が似ているかどうかの表。"""
    apart = np.bitwise_count(hashes[start:stop, None] ^ hashes[None, start:])
    similar = apart <= distance
    if vectors.shape[1] == 0:
        return similar

    checked = vectors.any(axis=1)
    can_check = checked[start:stop, None] & checked[None, start:]
    likeness = vectors[start:stop] @ vectors[start:].T
    confirmed = (apart <= distance * 2) & (likeness >= SAME_SCENE)
    if distance > 0:
        burst = np.abs(times[start:stop, None] - times[None, start:]) <= BURST_SECONDS
        confirmed |= burst & (likeness >= SAME_BURST)
    return np.where(can_check, confirmed, similar)
