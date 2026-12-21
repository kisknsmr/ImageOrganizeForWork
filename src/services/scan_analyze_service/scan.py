"""スキャン（フォルダ同期）: フォルダを走査して DB に登録する。"""
from __future__ import annotations

import logging
import os
import time
from typing import Optional

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import PercentCallback, StatusCallback, StopCallback
from src.utils import format_eta, is_ai_sorted_dirname, is_in_ai_folder, path_under_root

logger = logging.getLogger(__name__)


def run_scan(
    db: DatabaseManager,
    root_path: str,
    status_cb: Optional[StatusCallback] = None,
    percent_cb: Optional[PercentCallback] = None,
    should_stop: Optional[StopCallback] = None,
    include_videos: bool = False,
) -> dict:
    """ファイル走査を実行して DB に新規ファイルを登録する（既定は画像のみ・動画除外で高速化）。"""
    root = os.path.normpath(root_path)
    emit_status = status_cb or (lambda _msg: None)
    emit_percent = percent_cb or (lambda _n: None)
    stopper = should_stop or (lambda: False)
    allowed_exts = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS

    try:
        emit_status("DB登録パスの実在確認中...")
        n_pruned = db.prune_missing_file_paths(include_trash=True)
        if n_pruned:
            emit_status(f"実在しないパス {n_pruned} 件をDBから削除しました。フォルダ走査を続けます…")
    except Exception as exc:
        logger.error("run_scan prune_missing_file_paths failed: %s", exc, exc_info=True)

    emit_status(f"フォルダ走査中: {root}")
    disk_files: set[str] = set()

    # 探索フェーズは総数が未知でパーセントを出せないため、
    # 発見件数を時間ベース（約0.4秒毎）で通知して「動いている」ことを見せる。
    last_walk_emit = time.time()
    for current_root, dirs, files in os.walk(root):
        if stopper():
            return {"stopped": True, "registered": 0}
        # ゴミ箱および AI 分類済みフォルダ(_AI_*)には降りない（次回走査の高速化）
        dirs[:] = [
            d for d in dirs
            if d != config.TRASH_FOLDER_NAME and not is_ai_sorted_dirname(d, config.AI_FOLDER_PREFIX)
        ]
        if config.TRASH_FOLDER_NAME in current_root or is_in_ai_folder(
            os.path.join(current_root, "_"), config.AI_FOLDER_PREFIX
        ):
            continue
        for filename in files:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in allowed_exts:
                continue
            full_path = os.path.normpath(os.path.join(current_root, filename))
            if config.validate_path(full_path):
                disk_files.add(full_path)
        now = time.time()
        if now - last_walk_emit >= 0.4:
            emit_status(f"フォルダ走査中... 発見 {len(disk_files)} 件")
            last_walk_emit = now

    # Windows のパス大文字小文字ゆらぎで誤って削除→再登録されないよう normcase で差分比較する
    disk_by_key = {os.path.normcase(p): p for p in disk_files}
    db_by_key = {os.path.normcase(os.path.normpath(p)): os.path.normpath(p) for p in db.get_all_files()}

    new_files = [disk_by_key[k] for k in (disk_by_key.keys() - db_by_key.keys())]
    missing_keys = db_by_key.keys() - disk_by_key.keys()
    missing_files = [db_by_key[k] for k in missing_keys if path_under_root(db_by_key[k], root)]
    removed = len(missing_files)
    if missing_files:
        emit_status(f"削除同期: {removed:,} 件の古い情報を削除中...")
        db.remove_files(set(missing_files))

    total = len(new_files)
    if total == 0:
        if removed > 0:
            emit_status(f"完了: 新規 0 件 / 削除同期 {removed:,} 件（全 {len(disk_files):,} 件）")
        else:
            emit_status(f"最新の状態です（新規写真なし · 全 {len(disk_files):,} 件）")
        db.set_setting("root_path", root)
        emit_percent(100)
        return {"stopped": False, "registered": 0, "removed": removed, "total": len(disk_files)}

    emit_status(f"新規 {total:,} 件を取り込み中...")
    started_at = time.time()
    registered = 0
    for idx, path in enumerate(new_files, 1):
        if stopper():
            return {"stopped": True, "registered": registered, "removed": removed, "total": len(disk_files)}
        try:
            st = os.stat(path)
            inserted = db.insert_file(path, st.st_size, os.path.getmtime(path))
            if inserted:
                registered += 1
            if config.LOW_LOAD_MODE:
                time.sleep(config.LOW_LOAD_SLEEP_TIME)
            if idx % config.PROGRESS_UPDATE_INTERVAL_SCAN == 0 or idx == total:
                percent = int((idx / total) * 100)
                emit_percent(percent)
                elapsed = time.time() - started_at
                remain = (total - idx) / (idx / elapsed) if idx and elapsed > 0 else 0
                emit_status(f"新規登録中: {idx:,}/{total:,} 残り{format_eta(remain)}")
        except Exception as exc:
            logger.error("run_scan failed for path %s: %s", path, exc, exc_info=True)

    db.set_setting("root_path", root)
    removed_note = f" · 削除同期 {removed:,} 件" if removed > 0 else ""
    emit_status(f"完了: 新規 {registered:,} 件を追加しました（全 {len(disk_files):,} 件{removed_note}）")
    emit_percent(100)
    return {"stopped": False, "registered": registered, "removed": removed, "total": len(disk_files)}


def count_disk_files(root_path: str, include_videos: bool = False) -> int:
    """フォルダ配下の対象拡張子ファイル数をカウントする（DB登録は行わない、事前確認用）。"""
    root = os.path.normpath(root_path)
    allowed_exts = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
    count = 0
    for current_root, dirs, files in os.walk(root):
        dirs[:] = [
            d for d in dirs
            if d != config.TRASH_FOLDER_NAME and not is_ai_sorted_dirname(d, config.AI_FOLDER_PREFIX)
        ]
        if config.TRASH_FOLDER_NAME in current_root or is_in_ai_folder(
            os.path.join(current_root, "_"), config.AI_FOLDER_PREFIX
        ):
            continue
        for filename in files:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in allowed_exts:
                continue
            full_path = os.path.normpath(os.path.join(current_root, filename))
            if config.validate_path(full_path):
                count += 1
    return count
