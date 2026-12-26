"""AI 自動カテゴリー: カテゴリーフォルダへのまとめ移動と、まとめて元に戻す処理。"""
from __future__ import annotations

import logging
import os
import re
from typing import Optional

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate
from src.services.move_service import move_groups
from src.services.organize_service import sanitize_folder_name
from src.utils import ensure_ai_folder_name, path_under_root

logger = logging.getLogger(__name__)


def default_destination(db: DatabaseManager) -> str:
    root = db.get_setting("root_path")
    if not root:
        return ""
    return os.path.join(os.path.normpath(root), "カテゴリー別")


def existing_folder(db: DatabaseManager, path: str) -> str:
    """行き先に使う、もうあるフォルダ。対象フォルダの外・ゴミ箱・無いフォルダは使えない。"""
    root = db.get_setting("root_path")
    folder = os.path.normpath(path.strip()) if path.strip() else ""
    if not root or not folder or not path_under_root(folder, root) or not os.path.isdir(folder):
        raise ValueError("行き先のフォルダが見つからないか、対象フォルダの外にあります")
    trash = db.get_trash_folder()
    if trash and path_under_root(folder, trash):
        raise ValueError("ゴミ箱は行き先にできません")
    return folder


def last_folder_number(db: DatabaseManager, stem: str) -> int:
    """
    「_AI_<stem>_03」のような番号つきフォルダのうち、いちばん大きい番号を返す（無ければ 0）。

    新しい候補の番号をこの続きから付けないと、前に移したフォルダへ別の写真が混ざる。
    """
    pattern = re.compile(rf"[\\/]{re.escape(config.AI_FOLDER_PREFIX + stem)}_(\d+)[\\/]")
    return max((int(n) for path in db.get_all_files() for n in pattern.findall(path)), default=0)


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
    （folder を持つものは、そのもうあるフォルダへ移動し）
    Undo 用の移動履歴（move_history）を記録する。
    進捗コールバック・一時停止・中止（途中まで移動した分の Undo 保証）に対応。
    """
    root = os.path.normpath(destination_root.strip())
    if not root:
        raise ValueError("destination_root is empty")

    groups = []
    for cat in categories:
        name = sanitize_folder_name(str(cat.get("name", "")).strip())
        label = ensure_ai_folder_name(name, config.AI_FOLDER_PREFIX)
        folder = os.path.join(root, label)
        if cat.get("folder"):
            folder = existing_folder(db, str(cat["folder"]))
            label = os.path.basename(folder)
        file_ids = [int(fid) for fid in cat.get("file_ids", [])]
        groups.append({"folder": folder, "label": label, "file_ids": file_ids})
    return move_groups(db, groups, status_cb=status_cb, progress_cb=progress_cb,
                       should_stop=should_stop, wait_if_paused=wait_if_paused)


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
