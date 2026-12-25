"""API 窓口: 人物の顔認識・クラスタリング・人物別フォルダ。"""
from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Response

from ...services import face_service
from .. import state
from ..media import (
    _THUMB_CACHE_HEADERS,
)
from ..schemas import (
    FaceClusterRequest,
    PeopleDifferentRequest,
    PeopleDifferentUndoRequest,
    PeopleExportRequest,
    PeopleHighQualityRequest,
    PeopleMergeRequest,
    PersonIgnoreRequest,
    PersonRenameRequest,
)

router = APIRouter()


def _run_face_scan(
    similarity_threshold: Optional[float], min_faces: int, include_videos: bool = False, merge_similar: bool = False
) -> None:
    result = face_service.run_face_scan_job(
        state.db,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
        auto_cluster_threshold=similarity_threshold,
        auto_cluster_min_faces=min_faces,
        auto_cluster_merge_similar=merge_similar,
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
    batches = state.db.get_recent_move_batches(limit=10, name_prefix=face_service.AI_PEOPLE_PREFIX)
    return {
        **caps,
        "scan_stats": scan_stats,
        "destination_default": face_service.default_people_destination(state.db),
        "recent_batches": batches,
        "high_quality": _high_quality_status(),
    }


def _high_quality_status() -> dict:
    """高精度モードの入り切りと、準備の残り。recommended_similarity は、今使っている AI に合う値。"""
    pending = state.db.count_files_needing_face_hq(face_service.FACE_MODEL_ID)
    enabled = state.db.is_face_hq_enabled()
    return {
        "enabled": enabled,
        "pending_files": pending,
        "active": enabled and pending == 0,
        "recommended_similarity": face_service.recommended_similarity(state.db),
    }


@router.post("/api/people/high-quality")
def people_high_quality(payload: PeopleHighQualityRequest) -> dict:
    """高精度モードの入り切り。読み直しは、このあとの顔スキャンで行う。"""
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は切り替えできません")
    state.db.set_face_hq_enabled(payload.enabled)
    return _high_quality_status()


@router.post("/api/people/scan/start")
def people_scan_start(
    similarity_threshold: Optional[float] = Query(None, ge=0.25, le=0.75),
    min_faces: int = Query(2, ge=1, le=50),
    include_videos: bool = False,
    merge_similar: bool = False,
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
    state.start_job("face_scan", _run_face_scan, similarity_threshold, min_faces, include_videos, merge_similar)
    return {"started": True, "pending": stats["pending"], "job": state.jobs.snapshot()}


@router.post("/api/people/cluster")
def people_cluster(payload: FaceClusterRequest) -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は再クラスタリングできません")
    result = face_service.cluster_faces(
        state.db,
        similarity_threshold=payload.similarity_threshold,
        min_faces=payload.min_faces,
        merge_similar=payload.merge_similar,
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
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は統合できません")
    try:
        result = face_service.merge_people(state.db, payload.target_person_id, payload.source_person_ids)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="人物が見つかりません。画面を開き直してください") from exc
    return {"ok": True, "target_person_id": payload.target_person_id, **result}


@router.get("/api/people/merges")
def people_merges() -> dict:
    return {"merges": state.db.list_people_merges()}


@router.post("/api/people/merges/{merge_id}/undo")
def people_merge_undo(merge_id: int) -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は元に戻せません")
    try:
        result = face_service.undo_people_merge(state.db, merge_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="この統合は、もう元に戻してあります") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="先に、このあとで行った統合を元に戻してください") from exc
    return {"ok": True, **result}


@router.get("/api/people/same-candidates")
def people_same_candidates() -> dict:
    return face_service.suggest_same_people(state.db)


@router.post("/api/people/different")
def people_different(payload: PeopleDifferentRequest) -> dict:
    try:
        faces = face_service.mark_different_people(state.db, *payload.person_ids)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="人物が見つかりません。画面を開き直してください") from exc
    return {"ok": True, "face_ids": list(faces)}


@router.post("/api/people/different/undo")
def people_different_undo(payload: PeopleDifferentUndoRequest) -> dict:
    state.db.unmark_different_faces(*payload.face_ids)
    return {"ok": True}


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
