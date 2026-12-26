"""API 窓口: フォルダ別に整理（フォルダを選んで、その中の写真だけを見る・決める）。"""
from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from ...utils import path_under_root
from .. import state

router = APIRouter()


@router.get("/api/browse/folders")
def browse_folders() -> dict:
    return {"root_path": state.db.get_setting("root_path"), "folders": state.db.get_browse_folders()}


@router.get("/api/browse/photos")
def browse_photos(
    folder: str = Query(..., min_length=1),
    state_filter: Literal["all", "none", "keep", "discard", "skip"] = Query("all", alias="state"),
    search: str = "",
    page: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=500),
) -> dict:
    root = state.db.get_setting("root_path")
    folder = os.path.normpath(folder)
    if not root or not path_under_root(folder, root):
        raise HTTPException(status_code=400, detail="対象フォルダの中のフォルダを選んでください")
    return state.db.get_browse_page(folder, state=state_filter, search=search, page=page, limit=limit)
