"""API 窓口: 移動先フォルダの一覧・作成・OS で開く、設定の取得・更新。"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Request

from ...config import config
from .. import state
from ..schemas import (
    CreateFolderRequest,
    OpenFolderRequest,
    SettingsUpdateRequest,
)

router = APIRouter()


@router.get("/api/folders")
def folders() -> dict:
    """
    移動先候補のフォルダ一覧。

    UI 側でツリー表示するため、パス一覧に加えてライブラリのルートと
    フォルダごとのファイル数も返す（get_folder_tree は元々件数を持っている）。
    """
    tree = state.db.get_folder_tree()
    folder_list = sorted(tree.keys())
    return {
        "folders": folder_list,
        "root_path": state.db.get_setting("root_path"),
        "counts": tree,
    }


@router.post("/api/folders")
def create_folder(payload: CreateFolderRequest) -> dict:
    path = os.path.normpath(payload.path.strip())
    if not path or path in (".", ".."):
        raise HTTPException(status_code=400, detail="invalid folder path")
    invalid_chars = set('<>"|?*') if os.name == "nt" else set("\x00")
    if any(c in invalid_chars for c in path):
        raise HTTPException(status_code=400, detail="folder path contains invalid characters")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"failed to create folder: {exc}") from exc
    return {"ok": True, "path": path}


@router.post("/api/folders/open")
def open_folder_in_os(payload: OpenFolderRequest) -> dict:
    """指定フォルダ（未作成なら存在する親フォルダ）を OS のエクスプローラーで開く。"""
    import subprocess
    import sys

    target = os.path.normpath(payload.path.strip())
    if not target or not config.validate_path(target):
        raise HTTPException(status_code=400, detail="無効なフォルダパスです")
    if not os.path.isdir(target):
        parent = os.path.dirname(target)
        if parent and os.path.isdir(parent):
            target = parent
        else:
            raise HTTPException(status_code=404, detail="フォルダがまだ存在しません")
    try:
        if os.name == "nt":
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"フォルダを開けませんでした: {exc}") from exc
    return {"ok": True, "path": target}


@router.get("/api/settings")
def get_settings(request: Request) -> dict:
    return {
        "version": request.app.version,
        "root_path": state.db.get_setting("root_path"),
        "trash_folder": state.db.get_trash_folder() or config.get_default_trash_folder(),
        "db_name": config.DB_NAME,
        "include_ai_folders": state.db.includes_ai_folders(),
        "defaults": {
            "blur_threshold": config.DEFAULT_BLUR_THRESHOLD,
            "similarity_threshold": config.DEFAULT_SIMILARITY_THRESHOLD,
            "max_similarity_distance": config.MAX_SIMILARITY_DISTANCE,
            "min_file_size_kb": config.MIN_FILE_SIZE_THRESHOLD // 1024,
        },
        "extensions": {
            "image": sorted(config.IMAGE_EXTENSIONS),
            "video": sorted(config.VIDEO_EXTENSIONS),
        },
        "stats": state.db.get_library_stats(),
    }


@router.post("/api/settings")
def update_settings(payload: SettingsUpdateRequest, request: Request) -> dict:
    if payload.trash_folder is not None:
        folder = os.path.normpath(payload.trash_folder.strip())
        if not folder or folder in (".", ".."):
            raise HTTPException(status_code=400, detail="invalid trash folder path")
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"failed to create trash folder: {exc}") from exc
        state.db.set_trash_folder(folder)
    if payload.include_ai_folders is not None:
        # 取り込みや AI 解析の途中で範囲が変わると、件数と進み具合が食い違う
        if state.jobs.snapshot()["running"]:
            raise HTTPException(status_code=409, detail="処理の実行中は切り替えられません。終わってから変更してください")
        state.db.set_include_ai_folders(payload.include_ai_folders)
    return get_settings(request)
