"""
PhotoSortX v3 API server.

既存の Python コアを Tauri / React フロントエンドから呼び出すための薄い FastAPI ラッパー。
起動例:
    uvicorn src.api_server:app --host 127.0.0.1 --port 8765

このファイルは入口だけ。窓口の本体は src/api/routes/ に機能ごとに置いている。
共有の DB とジョブ係は src/api/state.py、リクエストの形は src/api/schemas.py。
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.job_manager import JobManager, JobState
from .api.routes import (
    ai,
    browse,
    bulk_move,
    cleanup,
    cross_events,
    files,
    folders,
    library,
    organize,
    people,
    preprocess,
    vault,
)
from .api.routes import jobs as job_routes
from .config import config

__all__ = ["app", "main", "JobManager", "JobState"]

app = FastAPI(title="PhotoSortX API", version=config.APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:1420",
        "http://127.0.0.1:1420",
        "tauri://localhost",
        "http://tauri.localhost",
        "https://tauri.localhost",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 窓口の登録順（分割前の並びに近い順。URL の横取りが無いことは tests/test_api_routes.py で確認）
app.include_router(library.router)
app.include_router(job_routes.router)
app.include_router(preprocess.router)
app.include_router(files.router)
app.include_router(folders.router)
app.include_router(browse.router)
app.include_router(cleanup.router)
app.include_router(organize.router)
app.include_router(ai.router)
app.include_router(bulk_move.router)
app.include_router(people.router)
app.include_router(cross_events.router)
app.include_router(vault.router)


def main() -> None:
    import uvicorn

    uvicorn.run("src.api_server:app", host="127.0.0.1", port=8765, reload=False)
