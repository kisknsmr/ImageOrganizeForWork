"""
API 窓口: 鍵付きフォルダ（鍵を作る・開く・閉じる・しまう・見る・戻す）。

開くと合い札（トークン）を返す。中身を見る・戻す窓口は、合い札が無いと使えない
（同じ PC の別のアプリや Web ページから、開いている間にのぞかれないようにするため）。
"""
from __future__ import annotations

import io
import os
from collections import Counter
from contextlib import contextmanager
from typing import Iterator

from fastapi import APIRouter, Header, HTTPException, Query, Response

from ...config import config
from ...image_formats import render_jpeg
from ...services import vault_service
from ...services.vault_service import VaultClosed, VaultError, VaultSession, WrongKey, crypto
from ...utils import strip_folder_mark
from .. import state
from ..schemas import (
    FileIdsRequest,
    VaultOpenRequest,
    VaultPasswordRequest,
    VaultRestoreRequest,
    VaultSetupRequest,
)

router = APIRouter()

_NO_STORE = {"Cache-Control": "no-store"}


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _folder_label(path: str) -> str:
    """確認の窓に出すフォルダ名（例: 仕事用・人物_○○・ゴミ箱）。"""
    name = os.path.basename(os.path.dirname(path))
    return "ゴミ箱" if name == config.TRASH_FOLDER_NAME else strip_folder_mark(name)


@contextmanager
def _as_http_errors() -> Iterator[None]:
    try:
        yield
    except VaultClosed as exc:
        raise HTTPException(status_code=423, detail=str(exc)) from exc
    except WrongKey as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except VaultError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _session(token: str) -> VaultSession:
    with _as_http_errors():
        return state.vault.session(token)


@router.get("/api/vault/status")
def vault_status() -> dict:
    """今の状態（new / closed / open / missing）。閉じている間は、枚数も名前も返さない。"""
    return state.vault.status()


@router.post("/api/vault/new-key")
def vault_new_key() -> dict:
    """予備の鍵を作って見せる。まだ何も保存しない。"""
    return {"spare_key": crypto.new_key()}


@router.post("/api/vault/setup")
def vault_setup(payload: VaultSetupRequest) -> dict:
    with _as_http_errors():
        return {"token": state.vault.setup(payload.password, payload.spare_key)}


@router.post("/api/vault/open")
def vault_open(payload: VaultOpenRequest) -> dict:
    with _as_http_errors():
        return {"token": state.vault.open(payload.password, payload.spare_key)}


@router.post("/api/vault/close")
def vault_close() -> dict:
    state.vault.close()
    return {"ok": True}


@router.post("/api/vault/touch")
def vault_touch(x_vault_token: str = Header("")) -> dict:
    """画面をさわったことを伝えて、自動で閉じるまでの時間を数え直す。"""
    _session(x_vault_token)
    return state.vault.status()


@router.post("/api/vault/password")
def vault_password(payload: VaultPasswordRequest, x_vault_token: str = Header("")) -> dict:
    with _as_http_errors():
        _session(x_vault_token).change_password(payload.password)
    return {"ok": True}


@router.get("/api/vault/items")
def vault_items(x_vault_token: str = Header("")) -> dict:
    session = _session(x_vault_token)
    return {"items": session.items(), "unreadable": session.unreadable}


@router.get("/api/vault/items/{item_id}/thumbnail")
def vault_thumbnail(item_id: int, token: str = Query("")) -> Response:
    with _as_http_errors():
        blob = _session(token).thumbnail(item_id)
    if not blob:
        raise HTTPException(status_code=404, detail="縮小画像がありません")
    return Response(content=blob, media_type="image/jpeg", headers=_NO_STORE)


@router.get("/api/vault/items/{item_id}/preview")
def vault_preview(item_id: int, token: str = Query(""), max_size: int = Query(1920, ge=320, le=4096)) -> Response:
    """大きく見る。開いた写真はメモリの中だけで扱い、ディスクには書かない。"""
    with _as_http_errors():
        session = _session(token)
        if session.info(item_id).get("content_type") == "video":
            return vault_thumbnail(item_id, token)
        data = session.read(item_id)
    try:
        blob = render_jpeg(io.BytesIO(data), max_size)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="画像を開けません") from exc
    return Response(content=blob, media_type="image/jpeg", headers=_NO_STORE)


@router.post("/api/vault/check")
def vault_check(payload: FileIdsRequest) -> dict:
    """しまう前の確認。同じ写真のコピーが、どのフォルダに何枚あるか。"""
    copies = vault_service.find_copies(state.db, payload.file_ids)
    chosen = {_path_key(row["path"]) for row in map(state.db.get_file_by_id, payload.file_ids) if row}
    others = {_path_key(path): path for paths in copies.values() for path in paths}
    folders = Counter(_folder_label(path) for key, path in others.items() if key not in chosen)
    return {
        "count": len(copies),
        "copies": sum(folders.values()),
        "folders": [{"name": name, "count": count} for name, count in folders.most_common()],
    }


@router.post("/api/vault/put")
def vault_put(payload: FileIdsRequest) -> dict:
    with _as_http_errors():
        state.vault.public()

    def target() -> None:
        state.jobs.set_result(vault_service.put_photos(
            state.vault, state.db, payload.file_ids, state.jobs.set_status, state.jobs.set_progress,
            state.jobs.should_stop, state.jobs.wait_if_paused))

    state.start_job("vault_put", target)
    return state.jobs.snapshot()


@router.post("/api/vault/restore")
def vault_restore(payload: VaultRestoreRequest, x_vault_token: str = Header("")) -> dict:
    session = _session(x_vault_token)

    def target() -> None:
        state.jobs.set_result(vault_service.restore_photos(
            session, state.db, payload.item_ids, state.jobs.set_status, state.jobs.set_progress,
            state.jobs.should_stop, state.jobs.wait_if_paused))

    state.start_job("vault_restore", target)
    return state.jobs.snapshot()
