"""API 窓口: まとめて移す（AI が入れ間違えた写真を、日ごとに別のフォルダへ）。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ...services import bulk_move_service
from .. import state
from ..schemas import BulkMoveRequest, BulkSimilarRequest

router = APIRouter()


def _run_bulk_move(file_ids: list[int], destination: str) -> None:
    result = bulk_move_service.move_photos(
        state.db,
        file_ids,
        destination,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
    )
    state.jobs.set_result(result)


@router.get("/api/bulk-move/folders")
def bulk_move_folders() -> dict:
    return bulk_move_service.list_folders(state.db)


@router.get("/api/bulk-move/photos")
def bulk_move_photos(folder: str = Query(..., min_length=1)) -> dict:
    try:
        return bulk_move_service.list_photos(state.db, folder)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/bulk-move/similar")
def bulk_move_similar(payload: BulkSimilarRequest) -> dict:
    return bulk_move_service.find_similar(
        state.db, payload.folder, payload.sample_ids, destination=payload.destination)


@router.post("/api/bulk-move/start")
def bulk_move_start(payload: BulkMoveRequest) -> dict:
    try:
        if payload.destination:
            target = payload.destination
        else:
            target = bulk_move_service.new_folder_path(
                state.db, payload.new_folder or "", exclude_from_ai=payload.exclude_from_ai)
        destination = bulk_move_service.check_destination(state.db, target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    state.start_job("bulk_move", _run_bulk_move, payload.file_ids, destination)
    return {"started": True, "destination": destination, "total": len(payload.file_ids)}
