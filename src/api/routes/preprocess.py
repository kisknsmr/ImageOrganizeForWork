"""API 窓口: 取込前の振り分け（種類別フォルダ）と空フォルダの削除。"""
from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter, HTTPException

from ...services.preprocess_service import (
    remove_empty_dirs,
    run_preprocess,
    sorted_parent,
    summarize_empty_dirs,
    summarize_folder,
)
from .. import state
from ..schemas import (
    EmptyDirsRemoveRequest,
    PreprocessStartRequest,
)

router = APIRouter()


def _run_preprocessor(root_path: str, full: bool) -> None:
    result = run_preprocess(
        root_path,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        full=full,
    )
    state.jobs.set_result(result)
    if not result.get("stopped"):
        recheck = f"・見直し移動{result['rechecked']}件" if result.get("rechecked") else ""
        message = (
            f"完了: 全{result['all_files']}件中 移動{result['moved']}件"
            f"（Pictures {result['pictures']} / Movies {result['movies']} / Others {result['others']}）"
            f"{recheck}・対応不要{result['already_sorted']}件・スキップ{result['skipped']}件"
        )
        state.jobs.set_status(message)


def _run_empty_dir_cleaner(root_path: str) -> None:
    result = remove_empty_dirs(
        root_path,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
    )
    state.jobs.set_result(result)
    if not result.get("stopped"):
        failed = f"・失敗{result['failed']}個" if result.get("failed") else ""
        depth = f"（最大{result['max_depth']}階層）" if result.get("removed") else ""
        state.jobs.set_status(f"完了: 空フォルダ{result['removed']}個を削除{depth}{failed}")


def _clean_path(raw: str) -> str:
    cleaned = raw.strip().strip('"').strip("'").strip()
    return os.path.normpath(cleaned) if cleaned else ""


@router.post("/api/preprocess/start")
def preprocess_start(payload: PreprocessStartRequest) -> dict:
    root_path = _clean_path(payload.root_path)
    if not root_path or not os.path.isdir(root_path):
        raise HTTPException(status_code=400, detail="指定されたフォルダが見つかりません")
    parent = sorted_parent(root_path)
    if parent:
        raise HTTPException(
            status_code=400, detail=f"ここは振り分け済みのフォルダの中です。1つ上の「{parent}」を選んでください")
    state.start_job("preprocess", _run_preprocessor, root_path, payload.mode == "full")
    return state.jobs.snapshot()


@router.get("/api/preprocess/check")
def preprocess_check(root_path: str, mode: Literal["incremental", "full"] = "incremental") -> dict:
    """
    振り分け対象の件数と内訳を事前に返す。

    スキャン用の /api/scan/check とは対象範囲が異なる（あちらは対応拡張子のみ・
    カテゴリフォルダの中も含む）。実行結果と数が食い違わないよう、
    run_preprocess と同じ collect_targets を使う。
    振り分け済みの 01/02/03 の中のときは数えずに、選ぶべきフォルダを sorted_parent で返す。
    """
    root = _clean_path(root_path)
    valid = bool(root) and os.path.isdir(root)
    parent = sorted_parent(root) if valid else None
    if not valid or parent:
        return {"root_path": root, "valid": valid, "sorted_parent": parent, "all_files": 0, "total": 0,
                "unsorted": 0, "misplaced": 0, "already_sorted": 0,
                "full": mode == "full", "pictures": 0, "movies": 0, "others": 0}
    return {"root_path": root, "valid": True, "sorted_parent": None, **summarize_folder(root, mode == "full")}


@router.get("/api/preprocess/empty-dirs")
def empty_dirs_check(root_path: str) -> dict:
    """削除できる空フォルダの個数・最大の深さ・先頭いくつかのパスを返す（削除はしない）。"""
    root = _clean_path(root_path)
    if not root or not os.path.isdir(root):
        return {"root_path": root, "valid": False, "total": 0, "max_depth": 0, "samples": []}
    return {"root_path": root, "valid": True, **summarize_empty_dirs(root)}


@router.post("/api/preprocess/empty-dirs/remove")
def empty_dirs_remove(payload: EmptyDirsRemoveRequest) -> dict:
    root_path = _clean_path(payload.root_path)
    if not root_path or not os.path.isdir(root_path):
        raise HTTPException(status_code=400, detail="指定されたフォルダが見つかりません")
    state.start_job("empty_dirs", _run_empty_dir_cleaner, root_path)
    return state.jobs.snapshot()
