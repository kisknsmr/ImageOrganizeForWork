"""API 窓口: 重複・ピンボケ・極小・類似（整理の候補）。"""
from __future__ import annotations

from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from ...config import config
from ...services.duplicate_service import run_full_hash
from .. import state

router = APIRouter()


def _run_full_hash() -> None:
    result = run_full_hash(state.db, status_cb=state.jobs.set_status, progress_cb=state.jobs.set_progress)
    state.jobs.set_result(result)


def _similar_groups(distance: int, max_items: int) -> tuple[list[dict], int, int]:
    """
    pHash のハミング距離が distance 以下の画像をグループ化する。

    Returns:
        (groups, scanned, available) — scanned は実際に比較した件数、
        available は打ち切り前の候補総数。max_items で切られたことを UI に伝える。
    """
    all_rows = state.db.get_files_with_phash()
    available = len(all_rows)
    rows = all_rows[:max_items]

    ids: list[int] = []
    hashes: list[int] = []
    for fid, _path, phash, _mtime, _size in rows:
        try:
            hashes.append(int(phash, 16))
        except (TypeError, ValueError):
            continue
        ids.append(fid)

    scanned = len(ids)
    if scanned == 0:
        return [], 0, available

    # 総当たりだが、XOR と popcount を numpy でベクトル化して 1 シード 1 回の演算にする。
    # Python ループで hamming_dist を呼ぶと 5000 件で 2500 万回の関数呼び出しになる。
    hash_arr = np.array(hashes, dtype=np.uint64)

    visited = np.zeros(scanned, dtype=bool)
    groups: list[dict] = []
    for i in range(scanned):
        if visited[i]:
            continue
        dist = np.bitwise_count(np.bitwise_xor(hash_arr, hash_arr[i]))
        member_idx = np.flatnonzero((dist <= distance) & ~visited)
        if member_idx.size < 2:
            continue
        visited[member_idx] = True
        groups.append(_group_payload([{"id": ids[j]} for j in member_idx]))
    return groups, scanned, available


def _group_payload(members: list[dict]) -> dict:
    enriched = []
    for member in members:
        file_row = state.db.get_file_by_id(member["id"])
        if file_row:
            enriched.append(file_row)
    best = _best_shot(enriched)
    return {
        "id": ",".join(str(item["id"]) for item in enriched),
        "count": len(enriched),
        "best_id": best["id"] if best else None,
        "items": enriched,
    }


def _best_shot(items: list[dict]) -> Optional[dict]:
    if not items:
        return None
    return max(items, key=lambda item: (float(item.get("blur_score") or 0), int(item.get("size") or 0)))


@router.get("/api/duplicates")
def duplicates(use_full_hash: bool = False) -> dict:
    # 簡易ハッシュのグループは pending_full_hash の算出にも使うので一度だけ計算する
    quick_groups = state.db.get_duplicate_groups(use_full_hash=False)
    raw_groups = state.db.get_duplicate_groups(use_full_hash=True) if use_full_hash else quick_groups

    groups = []
    for hash_value, size, ids in raw_groups:
        items = [row for fid in ids if (row := state.db.get_file_by_id(fid))]
        if len(items) < 2:
            continue
        groups.append({
            # 同じ簡易ハッシュでもサイズが異なれば別グループなので、
            # UI 側のキーにはハッシュとサイズの組を使う。
            "key": f"{hash_value}:{size}",
            "hash": hash_value,
            "size": size,
            "count": len(items),
            "items": items,
        })
    return {
        "groups": groups,
        "use_full_hash": use_full_hash,
        # 「完全 (精密)」は full_hash 列が埋まっていないと常に 0 件になる。
        # UI が計算ジョブを促せるように未計算件数を返す。
        "pending_full_hash": state.db.count_files_needing_full_hash(quick_groups=quick_groups),
    }


@router.post("/api/duplicates/full-hash/start")
def duplicates_full_hash_start() -> dict:
    pending = state.db.count_files_needing_full_hash()
    if pending == 0:
        return {"started": False, "pending": 0, "message": "完全ハッシュの計算対象はありません。", "job": state.jobs.snapshot()}
    state.start_job("full_hash", _run_full_hash)
    return {"started": True, "pending": pending, "job": state.jobs.snapshot()}


@router.get("/api/blurry")
def blurry(threshold: int = Query(config.DEFAULT_BLUR_THRESHOLD, ge=1, le=1000)) -> dict:
    rows = state.db.get_blurry_files(threshold)
    available = state.db.count_blurry_files(threshold)
    return {
        "items": [state.db.get_file_by_id(fid) for fid, _path in rows],
        # 上限で打ち切られたことを UI に伝える（黙って省略しない）
        "available": available,
        "limit": config.BLUR_LIST_LIMIT,
        "truncated": available > len(rows),
    }


@router.get("/api/tiny")
def tiny_files(
    max_size_kb: int = Query(config.MIN_FILE_SIZE_THRESHOLD // 1024, ge=1, le=1_000_000),
    limit: int = Query(5000, ge=1, le=50000),
) -> dict:
    max_size = max_size_kb * 1024
    rows = state.db.get_small_files(max_size, limit=limit)
    available = state.db.count_small_files(max_size)
    items = [row for fid, _path, _size in rows if (row := state.db.get_file_by_id(fid))]
    return {
        "max_size_kb": max_size_kb,
        "items": items,
        "available": available,
        "limit": limit,
        "truncated": available > len(rows),
    }


@router.get("/api/similar")
def similar(
    distance: int = Query(config.DEFAULT_SIMILARITY_THRESHOLD, ge=0, le=config.MAX_SIMILARITY_DISTANCE),
    max_items: int = Query(5000, ge=1, le=50000),
) -> dict:
    groups, scanned, available = _similar_groups(distance, max_items)
    return {
        "distance": distance,
        "groups": groups,
        "scanned": scanned,
        "available": available,
        "limit": max_items,
        "truncated": available > scanned,
    }


@router.get("/api/similar/{group_id}/best")
def similar_best(group_id: str) -> dict:
    try:
        ids = [int(part) for part in group_id.split(",") if part.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="group_id must be comma-separated file ids") from exc
    items = [row for fid in ids if (row := state.db.get_file_by_id(fid))]
    best = _best_shot(items)
    if not best:
        raise HTTPException(status_code=404, detail="group not found")
    return {"best": best}
