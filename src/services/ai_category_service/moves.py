"""AI 自動カテゴリー: カテゴリーフォルダへのまとめ移動と、まとめて元に戻す処理。"""
from __future__ import annotations

import logging
import os
import uuid
from typing import Optional

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate
from src.services.organize_service import sanitize_folder_name
from src.utils import ensure_ai_folder_name, path_under_root

logger = logging.getLogger(__name__)


def _default_destination(db: DatabaseManager) -> str:
    root = db.get_setting("root_path")
    if not root:
        return ""
    return os.path.join(os.path.normpath(root), "カテゴリー別")


def apply_category_plan(
    db: DatabaseManager,
    destination_root: str,
    categories: list[dict],
    *,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """
    選択されたカテゴリー計画を <destination_root>/_AI_<カテゴリー名>/ 直下へ移動し、
    Undo 用の移動履歴（move_history）を記録する。
    進捗コールバック・一時停止・中止（途中まで移動した分の Undo 保証）に対応。
    """
    import time

    root = os.path.normpath(destination_root.strip())
    if not root:
        raise ValueError("destination_root is empty")

    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    valid_cats = [c for c in categories if c.get("file_ids")]
    total_cats = len(valid_cats)
    total_files = sum(len(c.get("file_ids", [])) for c in valid_cats)

    batch_id = uuid.uuid4().hex[:12]
    total_moved = 0
    already_in_place = 0
    total_failed: list[int] = []
    history_rows: list[tuple[int, str, str, str]] = []
    folder_results: list[dict] = []
    processed = 0
    stopped = False
    last_emit_ts = 0.0

    emit(f"フォルダ移動を開始: {total_cats} フォルダ（計 {total_files:,} 件）")
    prog(0, total_files)

    for cat_idx, cat in enumerate(valid_cats, start=1):
        pause_wait()
        if stop():
            stopped = True
            break

        raw_name = str(cat.get("name", "")).strip()
        folder_name = ensure_ai_folder_name(sanitize_folder_name(raw_name), config.AI_FOLDER_PREFIX)
        file_ids = [int(fid) for fid in cat.get("file_ids", [])]
        if not file_ids:
            continue

        dest_dir = os.path.join(root, folder_name)
        emit(f"移動中: {folder_name}（{cat_idx}/{total_cats} フォルダ · {processed:,} / {total_files:,} 件）")
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except OSError as exc:
            logger.error("apply_category_plan: mkdir failed %s: %s", dest_dir, exc)
            total_failed.extend(file_ids)
            processed += len(file_ids)
            prog(processed, total_files)
            folder_results.append(
                {
                    "name": folder_name,
                    "path": dest_dir,
                    "moved": 0,
                    "failed_ids": file_ids,
                    "error": str(exc),
                }
            )
            continue

        moved = 0
        failed: list[int] = []
        for idx_in_cat, fid in enumerate(file_ids, start=1):
            pause_wait()
            if stop():
                stopped = True
                break

            row = db.get_file_by_id(fid)
            if not row or row.get("status") == "trash":
                failed.append(fid)
                processed += 1
                continue
            src = row["path"]
            filename = row.get("filename") or os.path.basename(src)
            if path_under_root(src, dest_dir):
                # 再分類しても行き先が同じ写真。イベント別のサブフォルダも崩さず、その場に残す
                already_in_place += 1
            else:
                dest_path = db.move_file_returning_dest(fid, src, dest_dir)
                if dest_path is None:
                    failed.append(fid)
                else:
                    moved += 1
                    history_rows.append((fid, src, dest_path, folder_name))

            processed += 1
            prog(processed, total_files)
            now = time.monotonic()
            if idx_in_cat == 1 or idx_in_cat == len(file_ids) or (now - last_emit_ts) >= 0.08:
                last_emit_ts = now
                emit(
                    f"移動中: {folder_name}（{cat_idx}/{total_cats}）· {filename}"
                    f"（{processed:,} / {total_files:,} 件）"
                )

        total_moved += moved
        total_failed.extend(failed)
        folder_results.append(
            {"name": folder_name, "path": dest_dir, "moved": moved, "failed_ids": failed}
        )
        if stopped:
            break

    if history_rows:
        db.record_move_history(batch_id, history_rows)

    prog(processed, total_files)
    stay_note = f" · もともと正しい場所 {already_in_place:,} 件" if already_in_place else ""
    if stopped:
        emit(f"移動を中止しました（途中まで {total_moved:,} 件を移動済み · Undo可）")
    elif total_failed:
        emit(
            f"完了: {total_moved:,} 件を {len(folder_results)} フォルダへ移動"
            f"（失敗 {len(total_failed):,} 件{stay_note}）"
        )
    else:
        emit(f"完了: {total_moved:,} 件を {len(folder_results)} フォルダへ移動しました（Undo可{stay_note}）")

    return {
        "batch_id": batch_id if history_rows else None,
        "moved": total_moved,
        "already_in_place": already_in_place,
        "failed_ids": total_failed,
        "folders": folder_results,
        "stopped": stopped,
    }


def undo_move_batch(
    db: DatabaseManager,
    batch_id: str,
    *,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
) -> dict:
    """指定バッチのカテゴリー移動をすべて元のパスへ戻し、空になったフォルダを片付ける。"""
    import time

    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)

    items = db.get_move_batch_items(batch_id)
    if not items:
        emit("元に戻す対象が見つかりませんでした")
        return {"batch_id": batch_id, "restored": 0, "failed_ids": [], "removed_dirs": 0}

    total = len(items)
    restored_ids: list[int] = []
    failed: list[int] = []
    touched_dirs: set[str] = set()
    last_emit_ts = 0.0

    emit(f"元のフォルダへ戻しています...（0 / {total:,} 件）")
    prog(0, total)

    for idx, (fid, src_path, dest_path, _cat) in enumerate(items, start=1):
        touched_dirs.add(os.path.dirname(dest_path))
        if src_path == "__LINK__":
            try:
                if os.path.exists(dest_path):
                    os.remove(dest_path)
                restored_ids.append(fid)
            except OSError:
                failed.append(fid)
        elif db.restore_moved_file(fid, dest_path, src_path):
            restored_ids.append(fid)
        else:
            failed.append(fid)
        prog(idx, total)
        now = time.monotonic()
        if idx == 1 or idx == total or (now - last_emit_ts) >= 0.08:
            last_emit_ts = now
            emit(f"元のフォルダへ戻しています...（{idx:,} / {total:,} 件）")

    db.forget_undone_moves(batch_id, [fid for fid in restored_ids if fid not in failed])
    restored = len(restored_ids)

    removed_dirs = 0
    for d in sorted(touched_dirs, key=len, reverse=True):
        try:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
                removed_dirs += 1
        except OSError:
            pass

    prog(total, total)
    extra = f"（空フォルダ {removed_dirs} 個削除）" if removed_dirs > 0 else ""
    not_restored = f"（戻せなかった写真 {len(failed):,} 件は、あとでもう一度試せます）" if failed else ""
    emit(f"完了: {restored:,} 件を元の場所へ戻しました{extra}{not_restored}")

    return {
        "batch_id": batch_id,
        "restored": restored,
        "failed_ids": failed,
        "removed_dirs": removed_dirs,
    }
