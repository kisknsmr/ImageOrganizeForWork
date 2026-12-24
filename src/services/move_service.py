"""
写真をフォルダへまとめて移し、あとから元に戻せるように記録する共通の処理。

AI 自動分類・日時イベントまとめ・まとめて移す の 3 つが、同じこの処理を使う。
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from typing import Optional, TypedDict

from src.database import DatabaseManager
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate
from src.utils import path_under_root

logger = logging.getLogger(__name__)

#: 進み具合の文字を書き換える間隔（秒）。速すぎると画面が読めない
_EMIT_INTERVAL_SEC = 0.08


class MoveGroup(TypedDict):
    """1 つの行き先と、そこへ移す写真"""

    folder: str
    label: str
    file_ids: list[int]


def _directly_in(path: str, folder: str) -> bool:
    """写真がフォルダの直下にあるか（子フォルダの中は含めない）"""
    return os.path.normcase(os.path.normpath(os.path.dirname(path))) == os.path.normcase(os.path.normpath(folder))


def move_groups(
    db: DatabaseManager,
    groups: list[MoveGroup],
    *,
    keep_subfolders: bool = True,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """
    写真を行き先ごとに移す。戻り値の batch_id で、全部まとめて元に戻せる。

    記録はフォルダ 1 つぶんごとに残す。途中で中止しても、アプリが落ちても、そこまでの分は元に戻せる。

    keep_subfolders: 行き先の子フォルダに入っている写真を「もう行き先にある」とみなして動かさない。
    自動分類が、イベント別に分けたサブフォルダを崩さないためのもの。人が行き先を選んだときは False にする。
    """
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)
    in_place = path_under_root if keep_subfolders else _directly_in

    groups = [g for g in groups if g["file_ids"]]
    total_files = sum(len(g["file_ids"]) for g in groups)
    batch_id = uuid.uuid4().hex[:12]
    recorded = 0
    total_moved = 0
    already_in_place = 0
    total_failed: list[int] = []
    folder_results: list[dict] = []
    processed = 0
    stopped = False
    last_emit = 0.0

    emit(f"フォルダ移動を開始: {len(groups)} フォルダ（計 {total_files:,} 件）")
    prog(0, total_files)

    for number, group in enumerate(groups, start=1):
        pause_wait()
        if stop():
            stopped = True
            break

        dest_dir, label, file_ids = group["folder"], group["label"], group["file_ids"]
        where = f"{label}（{number}/{len(groups)}）"
        emit(f"移動中: {where}（{processed:,} / {total_files:,} 件）")
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except OSError as exc:
            logger.error("move_groups: mkdir failed %s: %s", dest_dir, exc)
            total_failed.extend(file_ids)
            processed += len(file_ids)
            prog(processed, total_files)
            folder_results.append({"name": label, "path": dest_dir, "moved": 0, "failed_ids": file_ids,
                                   "error": f"フォルダ作成に失敗: {exc}"})
            continue

        history: list[tuple[int, str, str, str]] = []
        failed: list[int] = []
        try:
            for index, fid in enumerate(file_ids, start=1):
                pause_wait()
                if stop():
                    stopped = True
                    break
                row = db.get_file_by_id(fid)
                if not row or row.get("status") == "trash":
                    failed.append(fid)
                elif in_place(row["path"], dest_dir):
                    already_in_place += 1
                else:
                    dest_path = db.move_file_returning_dest(fid, row["path"], dest_dir)
                    if dest_path is None:
                        failed.append(fid)
                    else:
                        history.append((fid, row["path"], dest_path, label))
                processed += 1
                prog(processed, total_files)
                now = time.monotonic()
                if index in (1, len(file_ids)) or now - last_emit >= _EMIT_INTERVAL_SEC:
                    last_emit = now
                    name = (row or {}).get("filename") or ""
                    emit(f"移動中: {where} · {name}（{processed:,} / {total_files:,} 件）")
        finally:
            recorded += db.record_move_history(batch_id, history)

        total_moved += len(history)
        total_failed.extend(failed)
        folder_results.append({"name": label, "path": dest_dir, "moved": len(history), "failed_ids": failed})
        if stopped:
            break

    prog(processed, total_files)
    stay_note = f" · もともと正しい場所 {already_in_place:,} 件" if already_in_place else ""
    if stopped:
        emit(f"移動を中止しました（途中まで {total_moved:,} 件を移動済み · 元に戻せます）")
    elif total_failed:
        emit(f"完了: {total_moved:,} 件を {len(folder_results)} フォルダへ移動"
             f"（失敗 {len(total_failed):,} 件{stay_note}）")
    elif total_moved == 0:
        emit(f"完了: 動かす写真はありませんでした{f'（もともと正しい場所 {already_in_place:,} 件）' if already_in_place else ''}")
    else:
        emit(f"完了: {total_moved:,} 件を {len(folder_results)} フォルダへ移動しました（元に戻せます{stay_note}）")

    return {
        "batch_id": batch_id if recorded else None,
        "moved": total_moved,
        "already_in_place": already_in_place,
        "failed_ids": total_failed,
        "folders": folder_results,
        "stopped": stopped,
    }
