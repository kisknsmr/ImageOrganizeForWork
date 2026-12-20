"""
全窓口で共有する DB とジョブ係。

各窓口は `state.db` / `state.jobs` として使う。テストではここの db を一時 DB に差し替える。
"""
from __future__ import annotations

from typing import Callable

from fastapi import HTTPException

from ..database import DatabaseManager
from .job_manager import JobManager

db = DatabaseManager()
jobs = JobManager()


def start_job(kind: str, target: Callable[..., None], *args: object) -> None:
    """ジョブを開始する。別のジョブが実行中なら 409 を返す（全窓口で共通の断り方）。"""
    try:
        jobs.start(kind, target, *args)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
