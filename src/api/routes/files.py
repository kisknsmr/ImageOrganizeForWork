"""API 窓口: ファイル一覧・詳細・サムネイル・プレビュー・トリアージ・移動・ゴミ箱・削除。"""
from __future__ import annotations

import os
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Response

from ...config import config
from .. import state
from ..media import (
    _THUMB_CACHE_HEADERS,
    _image_dimensions_and_exif,
    _image_preview_bytes,
    _is_too_small,
    _video_dimensions,
)
from ..schemas import (
    BatchMoveRequest,
    BatchTriageRequest,
    FileIdsRequest,
    MoveFileRequest,
    TriageRequest,
)

router = APIRouter()


@router.get("/api/files")
def files(
    page: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=500),
    triage_status: Optional[Literal["keep", "discard", "skip"]] = None,
    content_type: Optional[str] = None,
    status: Optional[str] = None,
    untriaged_only: bool = False,
    include_trash: bool = False,
) -> dict:
    return state.db.get_files_page(
        page=page,
        limit=limit,
        triage_status=triage_status,
        include_trash=include_trash,
        content_type=content_type,
        status=status,
        untriaged_only=untriaged_only,
    )


@router.get("/api/files/{file_id}")
def file_detail(file_id: int) -> dict:
    row = state.db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="file not found")
    return row


@router.get("/api/files/{file_id}/thumbnail")
def file_thumbnail(file_id: int) -> Response:
    """
    サムネイルを返す。無い場合と、小さすぎる場合はその場で作り直して保存する。

    サムネイルは解析(Analyze)時にしか作られないため、未解析のライブラリでは
    一覧が壊れ画像で埋まっていた。初回だけ生成コストを払い、以降は DB から返す。
    """
    blob = state.db.get_thumbnail(file_id)
    if not blob or _is_too_small(blob):
        row = state.db.get_file_by_id(file_id)
        if not row:
            raise HTTPException(status_code=404, detail="file not found")
        try:
            regenerated = _image_preview_bytes(row["path"], config.WEB_THUMBNAIL_SIZE)
        except HTTPException:
            # 元ファイルが消えている等。既存の小さいサムネイルがあるなら使う
            if not blob:
                raise
        else:
            blob = regenerated
            state.db.save_thumbnail(file_id, blob)
    return Response(content=blob, media_type="image/jpeg", headers=_THUMB_CACHE_HEADERS)


@router.get("/api/files/{file_id}/info")
def file_info(file_id: int) -> dict:
    """
    プレビューペイン用のファイル詳細。

    サイズは DB の値ではなくディスクの実値を返す（スキャン後に差し替えられた
    ファイルでも実態と一致させるため）。画像の寸法は Pillow のヘッダ読み取りだけで
    取得するので、画素のデコードは発生しない。
    """
    row = state.db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="file not found")

    path = row["path"]
    parent_dir = os.path.dirname(path) if path else ""
    info = {
        "id": file_id,
        "path": path,
        "filename": row["filename"],
        "extension": row["extension"],
        "content_type": row["content_type"],
        "parent_folder": os.path.basename(parent_dir) if parent_dir else "",
        "triage_status": row.get("triage_status"),
        "blur_score": row.get("blur_score"),
        "quality_score": row.get("quality_score"),
        "exists": False,
        "size": row["size"],
        "mtime": row["mtime"],
        "width": None,
        "height": None,
        "taken_at": None,
        "camera": None,
        "lens": None,
        "focal_length": None,
        "aperture": None,
        "shutter_speed": None,
        "iso": None,
        "lat": None,
        "lon": None,
        "place_name": None,
    }

    if not config.validate_path(path) or not os.path.exists(path):
        return info

    info["exists"] = True
    try:
        info["size"] = os.path.getsize(path)
        info["mtime"] = os.path.getmtime(path)
    except OSError:
        pass

    if row["content_type"] == "video":
        width, height = _video_dimensions(path)
        info["width"], info["height"] = width, height
    else:
        meta = _image_dimensions_and_exif(path)
        info.update(meta)
        if info["lat"] is not None and info["lon"] is not None:
            lat_key = f"{info['lat']:.2f}"
            lon_key = f"{info['lon']:.2f}"
            info["place_name"] = state.db.get_cached_geocode(lat_key, lon_key)
    return info


@router.get("/api/files/{file_id}/preview")
def file_preview(file_id: int, max_size: int = Query(1920, ge=320, le=4096)) -> Response:
    row = state.db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="file not found")
    return Response(
        content=_image_preview_bytes(row["path"], max_size),
        media_type="image/jpeg",
        headers=_THUMB_CACHE_HEADERS,
    )


@router.post("/api/files/{file_id}/triage")
def triage_file(file_id: int, payload: TriageRequest) -> dict:
    ok = state.db.update_triage_status(file_id, payload.action)
    if not ok:
        raise HTTPException(status_code=404, detail="file not found or invalid action")
    return {"ok": True, "file": state.db.get_file_by_id(file_id)}


@router.post("/api/files/batch-triage")
def batch_triage(payload: BatchTriageRequest) -> dict:
    before = state.db.batch_update_triage_status([(item.id, item.action) for item in payload.items])
    return {
        "ok": True,
        "updated": len(before),
        # このまま送り返すと元に戻る
        "previous": [{"id": fid, "action": action} for fid, action in before],
    }


@router.post("/api/files/{file_id}/trash")
def move_file_to_trash(file_id: int) -> dict:
    ok = state.db.move_to_trash(file_id)
    if not ok:
        raise HTTPException(status_code=400, detail="failed to move file to trash")
    return {"ok": True}


@router.post("/api/files/{file_id}/move")
def move_file(file_id: int, payload: MoveFileRequest) -> dict:
    row = state.db.get_file_by_id(file_id)
    if not row:
        raise HTTPException(status_code=404, detail="file not found")
    folder = os.path.normpath(payload.destination_folder)
    if not os.path.isdir(folder):
        raise HTTPException(status_code=400, detail="destination folder does not exist")
    ok = state.db.move_file_to_folder(file_id, row["path"], folder)
    if not ok:
        raise HTTPException(status_code=400, detail="failed to move file")
    return {"ok": True, "file": state.db.get_file_by_id(file_id)}


@router.post("/api/files/batch-move")
def batch_move(payload: BatchMoveRequest) -> dict:
    folder = os.path.normpath(payload.destination_folder)
    if not os.path.isdir(folder):
        raise HTTPException(status_code=400, detail="destination folder does not exist")
    moved = 0
    failed: list[int] = []
    for file_id in payload.file_ids:
        row = state.db.get_file_by_id(file_id)
        if not row:
            failed.append(file_id)
            continue
        if state.db.move_file_to_folder(file_id, row["path"], folder):
            moved += 1
        else:
            failed.append(file_id)
    return {"ok": True, "moved": moved, "failed_ids": failed}


@router.post("/api/files/batch-trash")
def batch_move_to_trash(payload: FileIdsRequest) -> dict:
    moved = 0
    failed: list[int] = []
    for file_id in payload.file_ids:
        if state.db.move_to_trash(file_id):
            moved += 1
        else:
            failed.append(file_id)
    return {"ok": True, "moved": moved, "failed_ids": failed}


@router.post("/api/files/batch-restore")
def batch_restore(payload: FileIdsRequest) -> dict:
    """ゴミ箱の写真を元の場所へ戻す。戻せなかったものは failed_ids で返す"""
    failed = [file_id for file_id in payload.file_ids if not state.db.restore_from_trash(file_id)]
    return {"ok": True, "restored": len(payload.file_ids) - len(failed), "failed_ids": failed}


@router.delete("/api/files/{file_id}")
def delete_file_record(file_id: int) -> dict:
    ok = state.db.delete_file_record(file_id)
    if not ok:
        raise HTTPException(status_code=400, detail="failed to delete file record")
    return {"ok": True}


@router.get("/api/files/{file_id}/permanent-delete-check")
def permanent_delete_check(file_id: int) -> dict:
    return {
        "allowed": state.db.is_permanent_delete_allowed(file_id),
        "blocked_reason": state.db.permanent_delete_blocked_reason(file_id),
    }


@router.post("/api/files/{file_id}/permanent-delete")
def permanent_delete(file_id: int) -> dict:
    block = state.db.permanent_delete_blocked_reason(file_id)
    if block:
        raise HTTPException(status_code=400, detail=block)
    ok = state.db.permanently_delete_file(file_id, force=False)
    if not ok:
        raise HTTPException(status_code=400, detail="failed to permanently delete file")
    return {"ok": True}


@router.get("/api/triage/next")
def triage_next(after_id: int = Query(0, ge=0)) -> dict:
    row = state.db.get_next_triage_file(after_id=after_id)
    return {"item": row}
