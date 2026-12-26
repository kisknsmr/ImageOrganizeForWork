"""API 窓口: ライブラリの統計・スキャン・解析・読み込み記録の消去。"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Request

from ...services.scan_analyze_service import compare_with_disk, run_analyze, run_scan
from .. import state
from ..schemas import (
    LibraryClearRequest,
    ScanStartRequest,
)

router = APIRouter()


def _clean_path(raw: str) -> str:
    """Windows エクスプローラー「パスのコピー」で付く両端の引用符や空白を取り除いて正規化する。"""
    cleaned = raw.strip().strip('"').strip("'").strip()
    return os.path.normpath(cleaned) if cleaned else ""


def _run_scanner(root_path: str, include_videos: bool = False, auto: bool = False) -> None:
    result = run_scan(
        state.db,
        root_path=root_path,
        status_cb=state.jobs.set_status,
        percent_cb=state.jobs.set_percent,
        should_stop=state.jobs.should_stop,
        include_videos=include_videos,
        auto=auto,
    )
    state.jobs.set_result(result)


def _run_analyzer() -> None:
    result = run_analyze(
        state.db,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
    )
    state.jobs.set_result(result)


@router.get("/api/health")
def health(request: Request) -> dict:
    return {"ok": True, "version": request.app.version, "stats": state.db.get_library_stats()}


@router.get("/api/library/stats")
def library_stats() -> dict:
    return state.db.get_library_stats()


@router.post("/api/scan/start")
def scan_start(payload: ScanStartRequest) -> dict:
    root_path = _clean_path(payload.root_path)
    if not root_path or not os.path.isdir(root_path):
        raise HTTPException(status_code=400, detail="指定されたフォルダが見つかりません")
    # 走査完了を待たずに現在のライブラリを切り替える。
    # 完了時にしか保存しないと、途中でエラー/中断したときに
    # フォルダを変えたのに Home が前のライブラリを表示し続けてしまう。
    state.db.set_setting("root_path", root_path)
    state.start_job("auto_scan" if payload.auto else "scan", _run_scanner, root_path, payload.include_videos, payload.auto)
    return state.jobs.snapshot()


@router.get("/api/scan/status")
def scan_status() -> dict:
    return state.jobs.snapshot()


@router.get("/api/scan/check")
def scan_check(root_path: str, include_videos: bool = False) -> dict:
    root = _clean_path(root_path)
    valid = bool(root) and os.path.isdir(root)
    stats = state.db.get_root_scope_stats(root) if valid else {
        "total": 0, "analyzed": 0, "unprocessed": 0, "unsorted": 0}
    disk = compare_with_disk(state.db, root, include_videos=include_videos) if valid else {
        "disk_count": 0, "new_on_disk": 0, "missing_on_disk": 0}
    return {
        "root_path": root,
        "valid": valid,
        "include_videos": include_videos,
        **disk,
        **stats,
        "already_up_to_date": (stats["total"] > 0 and stats["unprocessed"] == 0
                               and disk["new_on_disk"] == 0 and disk["missing_on_disk"] == 0),
    }


@router.post("/api/analyze/reset")
def analyze_reset(payload: ScanStartRequest) -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="job is already running")
    root = _clean_path(payload.root_path)
    reset_count = state.db.reset_analysis_under_root(root)
    return {"reset": reset_count}


@router.post("/api/library/clear")
def library_clear(payload: LibraryClearRequest) -> dict:
    """
    前回の読み込み記録（スキャンで取り込んだファイル一覧と関連キャッシュ）を消す。

    ディスク上のファイルには触れない。ゴミ箱の記録は復元できなくなるため残す。
    """
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="job is already running")

    if payload.scope == "all":
        root = None
    else:
        raw_root = payload.root_path or state.db.get_setting("root_path")
        # 現在のライブラリが未設定でも残骸レコードが残っていれば全クリアへフォールバックして詰まないようにする
        root = _clean_path(raw_root) if raw_root else None

    result = state.db.clear_scan_records(root)
    return {**result, "root_path": root, "scope": payload.scope}


@router.post("/api/analyze/start")
def analyze_start() -> dict:
    if state.db.get_unprocessed_count() == 0:
        stats = state.db.get_library_stats()
        if stats["total"] == 0:
            message = "登録されたファイルがありません。先にフォルダをスキャンしてください。"
        else:
            message = f"解析対象はありません。登録済み{stats['total']}件はすべて解析済みです。"
        return {"started": False, "message": message, "job": state.jobs.snapshot()}
    state.start_job("analyze", _run_analyzer)
    return {"started": True, "job": state.jobs.snapshot()}
