"""API 窓口: 分類後フォルダの深掘り（時間・場所のクロス分類）。"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Query

from ...services import cross_event_service
from .. import state
from ..schemas import (
    CrossEventApplyRequest,
    CrossGeocodeRequest,
)

router = APIRouter()


def _run_exif_scan(include_videos: bool = False) -> None:
    result = cross_event_service.run_exif_scan_job(
        state.db,
        include_videos=include_videos,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
    )
    state.jobs.set_result(result)


def _run_geocode(points: list[tuple[float, float]]) -> None:
    result = cross_event_service.run_geocode_events_job(
        state.db,
        points=points,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
    )
    state.jobs.set_result(result)


def _run_cross_move(target_folder: str, events: list[dict], companion_mode: str) -> None:
    result = cross_event_service.apply_cross_events(
        state.db,
        target_folder=target_folder,
        events=events,
        companion_mode=companion_mode,  # type: ignore[arg-type]
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
    )
    state.jobs.set_result(result)


# ----------------------------------------------------------------------
# Phase 3: 分類後フォルダ深掘り × 時間・場所クロス分類
# ----------------------------------------------------------------------
@router.get("/api/cross-events/folders")
def cross_events_folders(include_videos: bool = False) -> dict:
    return {
        "folders": cross_event_service.list_cross_folders(state.db, include_videos=include_videos),
        "exif_stats": state.db.get_exif_scan_stats(include_videos=include_videos),
        "recent_batches": state.db.get_recent_move_batches(limit=10),
    }


@router.post("/api/cross-events/exif/start")
def cross_events_exif_start(include_videos: bool = False) -> dict:
    stats = state.db.get_exif_scan_stats(include_videos=include_videos)
    if stats["pending"] == 0:
        return {
            "started": False,
            "message": f"全 {stats['scanned']:,} 件の撮影日時・GPS は取得済みです。",
            "job": state.jobs.snapshot(),
        }
    state.start_job("exif_scan", _run_exif_scan, include_videos)
    return {"started": True, "pending": stats["pending"], "job": state.jobs.snapshot()}


@router.get("/api/cross-events/preview")
def cross_events_preview(
    target_folder: str = Query(..., min_length=1),
    gap_hours: float = Query(24.0, ge=0.5, le=48.0),
    window_hours: float = Query(2.0, ge=0.0, le=72.0),
    max_distance_km: float = Query(5.0, ge=0.5, le=100.0),
    min_anchor_count: int = Query(2, ge=1, le=50),
    pull_from_ai_folders: bool = True,
    pull_source: str = Query("all"),
    include_videos: bool = False,
    max_preview_items: int = Query(8, ge=1, le=30),
) -> dict:
    folder = os.path.normpath(target_folder)
    if not os.path.isdir(folder):
        raise HTTPException(status_code=400, detail="指定フォルダが見つかりません")
    return cross_event_service.build_cross_events(
        state.db,
        target_folder=folder,
        gap_hours=gap_hours,
        window_hours=window_hours,
        max_distance_km=max_distance_km,
        min_anchor_count=min_anchor_count,
        pull_from_ai_folders=pull_from_ai_folders,
        pull_source=pull_source,
        include_videos=include_videos,
        max_preview_items=max_preview_items,
    )


@router.post("/api/cross-events/geocode/start")
def cross_events_geocode_start(payload: CrossGeocodeRequest) -> dict:
    pts: list[tuple[float, float]] = []
    for item in payload.points:
        if len(item) >= 2:
            pts.append((float(item[0]), float(item[1])))
    if not pts:
        raise HTTPException(status_code=400, detail="GPS 座標が指定されていません")
    state.start_job("geocode", _run_geocode, pts)
    return {"started": True, "count": len(pts), "job": state.jobs.snapshot()}


@router.post("/api/cross-events/apply/start")
def cross_events_apply_start(payload: CrossEventApplyRequest) -> dict:
    folder = os.path.normpath(payload.target_folder)
    if not os.path.isdir(folder):
        raise HTTPException(status_code=400, detail="対象フォルダが存在しません")
    ev_list = [e.model_dump() for e in payload.events]
    total_files = sum(
        len(e.get("anchor_file_ids", [])) + len(e.get("companion_file_ids", [])) for e in ev_list
    )
    state.start_job("cross_move", _run_cross_move, folder, ev_list, payload.companion_mode)
    return {"started": True, "total": total_files, "job": state.jobs.snapshot()}
