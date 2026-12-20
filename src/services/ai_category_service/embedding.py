"""AI 自動カテゴリー: 全写真の AI 特徴ベクトルを計算して DB に保存するジョブ。"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import numpy as np

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate

from .clip_engine import (
    MODEL_ID,
    OnnxClipEngine,
    _engine,
    _load_clip_tensor,
)

logger = logging.getLogger(__name__)


def run_embedding_job(
    db: DatabaseManager,
    batch_size: int = 32,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
    engine: Optional[OnnxClipEngine] = None,
    include_videos: bool = False,
) -> dict:
    """
    未計算のファイルに対して CLIP 特徴ベクトルをバッチ計算し SQLite へ保存する。
    既定では写真のみ対象（動画は VideoCapture が重く走査を遅くするため除外）。
    一時停止・再開・中止に対応し、途中まで計算した分もそのまま自動カテゴリー発見に使える。
    """
    clip = engine or _engine
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    clip.ensure_loaded(status_cb=emit)

    stats0 = db.get_embedding_stats(MODEL_ID, include_videos=include_videos)
    total_pending = stats0["pending"]
    if total_pending == 0:
        emit(f"AI 特徴解析は完了済みです（{stats0['embedded']:,} 件）")
        return {
            "embedded": 0,
            "skipped": 0,
            "total": stats0["total"],
            "already_embedded": stats0["embedded"],
            "stopped": False,
            "accelerator": clip.active_accelerator,
        }

    processed = 0
    embedded_now = 0
    skipped_now = 0
    stopped = False
    cursor_id = 0
    workers = max(2, min(6, config.ANALYZE_WORKERS))

    emit(f"AI 特徴解析を開始 ({clip.active_accelerator}): 対象 {total_pending:,} 件")
    prog(0, total_pending)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            pause_wait()
            if stop():
                stopped = True
                break

            batch = db.get_files_needing_embedding(
                MODEL_ID, limit=batch_size, after_id=cursor_id, include_videos=include_videos
            )
            if not batch:
                break
            cursor_id = batch[-1][0]

            # 画像デコード＆前処理を並列実行
            futures = [
                (fid, pool.submit(_load_clip_tensor, db, fid, path, ext))
                for fid, path, ext in batch
            ]
            valid_ids: list[int] = []
            tensors: list[np.ndarray] = []
            skipped_rows: list[tuple[int, str, int, bytes]] = []
            for fid, fut in futures:
                tensor = fut.result()
                if tensor is not None:
                    valid_ids.append(fid)
                    tensors.append(tensor)
                else:
                    skipped_now += 1
                    # 読込不可・不在ファイルは dim=0 で記録し、次回以降「未解析」に残ってループしないようにする
                    skipped_rows.append((fid, MODEL_ID, 0, b""))

            rows_to_save: list[tuple[int, str, int, bytes]] = []
            if tensors:
                arr = np.stack(tensors, axis=0)
                vecs = clip.encode_images(arr)
                rows_to_save.extend(
                    (fid, MODEL_ID, int(vecs.shape[1]), vec.astype(np.float32).tobytes())
                    for fid, vec in zip(valid_ids, vecs)
                )
                embedded_now += len(valid_ids)
            if skipped_rows:
                rows_to_save.extend(skipped_rows)
            if rows_to_save:
                db.save_embeddings_batch(rows_to_save)

            processed += len(batch)
            prog(min(processed, total_pending), total_pending)
            emit(
                f"AI 特徴解析中 ({clip.active_accelerator}): "
                f"{min(processed, total_pending):,} / {total_pending:,} 件"
            )

    if stopped:
        emit(f"中止しました（今回 {embedded_now:,} 件を保存済み）")
    else:
        emit(f"完了: {embedded_now:,} 件の AI 特徴解析を保存しました（スキップ {skipped_now:,} 件）")

    return {
        "embedded": embedded_now,
        "skipped": skipped_now,
        "total": stats0["total"],
        "stopped": stopped,
        "accelerator": clip.active_accelerator,
    }
