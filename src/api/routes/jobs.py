"""API 窓口: 実行中ジョブの一時停止・再開・中止・結果の消去。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import state

router = APIRouter()


@router.post("/api/jobs/pause")
def jobs_pause() -> dict:
    """実行中のジョブを一時停止する。停止はバッチ境界で効く。"""
    if not state.jobs.pause():
        raise HTTPException(status_code=409, detail="no running job to pause")
    return state.jobs.snapshot()


@router.post("/api/jobs/resume")
def jobs_resume() -> dict:
    if not state.jobs.resume():
        raise HTTPException(status_code=409, detail="job is not paused")
    return state.jobs.snapshot()


@router.post("/api/jobs/cancel")
def jobs_cancel() -> dict:
    """実行中のジョブを中止する。処理済みの分は DB に残る。"""
    if not state.jobs.cancel():
        raise HTTPException(status_code=409, detail="no running job to cancel")
    return state.jobs.snapshot()


@router.post("/api/jobs/reset")
def jobs_reset() -> dict:
    """直前のジョブ結果の表示を消す（実行中は不可）。"""
    if not state.jobs.reset():
        raise HTTPException(status_code=409, detail="job is still running")
    return state.jobs.snapshot()
