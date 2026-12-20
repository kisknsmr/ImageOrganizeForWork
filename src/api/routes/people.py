"""API 窓口: 人物の顔認識・クラスタリング・人物別フォルダ。"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Query, Response

from ...services import face_service
from .. import state
from ..media import (
    _THUMB_CACHE_HEADERS,
)
from ..schemas import (
    FaceClusterRequest,
    PeopleExportRequest,
    PeopleMergeRequest,
    PersonIgnoreRequest,
    PersonRenameRequest,
)

router = APIRouter()


def _run_face_scan(
    similarity_threshold: float, min_faces: int, include_videos: bool = False
) -> None:
    result = face_service.run_face_scan_job(
        state.db,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
        auto_cluster_threshold=similarity_threshold,
        auto_cluster_min_faces=min_faces,
        include_videos=include_videos,
    )
    state.jobs.set_result(result)


def _run_people_export(destination_root: str, people_items: list[dict], mode: str) -> None:
    result = face_service.export_people_folders(
        state.db,
        destination_root=destination_root,
        people_items=people_items,
        mode=mode,  # type: ignore[arg-type]
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
    )
    state.jobs.set_result(result)


def _run_people_undo(batch_id: str) -> None:
    result = face_service.undo_people_export_batch(
        state.db,
        batch_id,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
    )
    state.jobs.set_result(result)


# ----------------------------------------------------------------------
# Phase 2: 人物の顔認識・クラスタリング＆人物別フォルダ（NTFS ハードリンク）
# ----------------------------------------------------------------------
@router.get("/api/people/capabilities")
def people_capabilities(include_videos: bool = False) -> dict:
    caps = face_service.runtime_capabilities()
    scan_stats = state.db.get_face_scan_stats(face_service.FACE_MODEL_ID, include_videos=include_videos)
    batches = state.db.get_recent_move_batches(limit=10)
    return {
        **caps,
        "scan_stats": scan_stats,
        "destination_default": face_service.default_people_destination(state.db),
        "recent_batches": batches,
    }


@router.post("/api/people/scan/start")
def people_scan_start(
    similarity_threshold: float = Query(0.42, ge=0.25, le=0.75),
    min_faces: int = Query(2, ge=1, le=50),
    include_videos: bool = False,
) -> dict:
    caps = face_service.runtime_capabilities()
    if not caps["available"]:
        raise HTTPException(status_code=503, detail=caps.get("error") or "顔認識ランタイムが利用できません")
    stats = state.db.get_face_scan_stats(face_service.FACE_MODEL_ID, include_videos=include_videos)
    if stats["total"] == 0:
        return {
            "started": False,
            "message": "登録されたファイルがありません。先にフォルダをスキャンしてください。",
            "job": state.jobs.snapshot(),
        }
    state.start_job("face_scan", _run_face_scan, similarity_threshold, min_faces, include_videos)
    return {"started": True, "pending": stats["pending"], "job": state.jobs.snapshot()}


@router.post("/api/people/cluster")
def people_cluster(payload: FaceClusterRequest) -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は再クラスタリングできません")
    result = face_service.cluster_faces(
        state.db,
        similarity_threshold=payload.similarity_threshold,
        min_faces=payload.min_faces,
    )
    return {"ok": True, **result}


@router.get("/api/people")
def people_list(include_ignored: bool = False, include_videos: bool = False) -> dict:
    people = state.db.list_people_summary(include_ignored=include_ignored)
    scan_stats = state.db.get_face_scan_stats(face_service.FACE_MODEL_ID, include_videos=include_videos)
    return {
        "people": people,
        "scan_stats": scan_stats,
        "destination_default": face_service.default_people_destination(state.db),
        "ai_people_prefix": face_service.AI_PEOPLE_PREFIX,
    }


@router.get("/api/faces/{face_id}/avatar")
def face_avatar(face_id: int, size: int = Query(192, ge=64, le=512)) -> Response:
    data = face_service.crop_face_avatar_bytes(state.db, face_id, size=size)
    if not data:
        raise HTTPException(status_code=404, detail="face avatar not found")
    return Response(content=data, media_type="image/jpeg", headers=_THUMB_CACHE_HEADERS)


@router.post("/api/people/{person_id}/rename")
def person_rename(person_id: int, payload: PersonRenameRequest) -> dict:
    ok = state.db.rename_person(person_id, payload.name)
    if not ok:
        raise HTTPException(status_code=404, detail="person not found")
    return {"ok": True, "id": person_id, "name": payload.name.strip()}


@router.post("/api/people/{person_id}/ignore")
def person_ignore(person_id: int, payload: PersonIgnoreRequest) -> dict:
    ok = state.db.set_person_ignored(person_id, payload.ignored)
    if not ok:
        raise HTTPException(status_code=404, detail="person not found")
    return {"ok": True, "id": person_id, "ignored": payload.ignored}


@router.post("/api/people/merge")
def people_merge(payload: PeopleMergeRequest) -> dict:
    moved_faces = state.db.merge_people(payload.target_person_id, payload.source_person_ids)
    return {"ok": True, "target_person_id": payload.target_person_id, "merged_faces": moved_faces}


@router.post("/api/people/export")
def people_export(payload: PeopleExportRequest) -> dict:
    root = os.path.normpath(payload.destination_root)
    parent = os.path.dirname(root) or root
    if not os.path.isdir(root) and not os.path.isdir(parent):
        raise HTTPException(status_code=400, detail="出力先フォルダ（または親フォルダ）が存在しません")
    try:
        os.makedirs(root, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"出力先フォルダを作成できません: {exc}") from exc
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は出力できません")
    result = face_service.export_people_folders(
        state.db,
        destination_root=root,
        people_items=[p.model_dump() for p in payload.people],
        mode=payload.mode,
    )
    return {"ok": True, **result}


@router.post("/api/people/export/start")
def people_export_start(payload: PeopleExportRequest) -> dict:
    root = os.path.normpath(payload.destination_root)
    parent = os.path.dirname(root) or root
    if not os.path.isdir(root) and not os.path.isdir(parent):
        raise HTTPException(status_code=400, detail="出力先フォルダ（または親フォルダ）が存在しません")
    try:
        os.makedirs(root, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"出力先フォルダを作成できません: {exc}") from exc
    people = [p.model_dump() for p in payload.people]
    total_files = sum(len(p.get("file_ids", [])) for p in people)
    state.start_job("people_export", _run_people_export, root, people, payload.mode)
    return {"started": True, "total": total_files, "job": state.jobs.snapshot()}


@router.post("/api/people/export/{batch_id}/undo")
def people_export_undo(batch_id: str) -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は元に戻せません")
    result = face_service.undo_people_export_batch(state.db, batch_id)
    return {"ok": True, **result}


@router.post("/api/people/export/{batch_id}/undo/start")
def people_export_undo_start(batch_id: str) -> dict:
    state.start_job("people_undo", _run_people_undo, batch_id)
    return {"started": True, "job": state.jobs.snapshot()}


@router.post("/api/people/reset")
def people_reset() -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中はリセットできません")
    res = state.db.clear_face_data()
    return {"ok": True, **res}
