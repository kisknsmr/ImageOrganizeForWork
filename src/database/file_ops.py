"""DatabaseManager の部品: ファイルの移動・ゴミ箱・完全削除・元に戻す。"""
import logging
import math
import os
import shutil
import sqlite3
import time
from datetime import datetime
from typing import List, Optional, Tuple

from src.config import config

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class FileOpsMixin(DatabaseBase):
    """ファイルの移動・ゴミ箱・完全削除・元に戻す"""

    def move_file_to_folder(self, fid: int, src: str, folder: str) -> bool:
        if not config.validate_path(src) or not config.validate_path(folder):
            logger.warning(f"Invalid path for move_file_to_folder: src={src}, folder={folder}")
            return False
        try:
            name = os.path.basename(src)
            dest = os.path.join(folder, name)
            if os.path.abspath(os.path.dirname(src)) == os.path.abspath(folder):
                return True
            if os.path.exists(dest):
                base, ext = os.path.splitext(name)
                dest = os.path.join(folder, f"{base}_{int(time.time())}{ext}")
            shutil.move(src, dest)
            with self.lock:
                try:
                    self.conn.execute(
                        "UPDATE files SET path = ?, status = 'sorted', trashed_at = NULL WHERE id = ?",
                        (dest, fid),
                    )
                    self.conn.commit()
                except sqlite3.Error as db_error:
                    logger.error(f"Failed to update DB after file move: {db_error}")
                    return False
            return True
        except (OSError, IOError, shutil.Error) as e:
            logger.error(f"Failed to move file {src} to {folder}: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error moving file {src} to {folder}: {e}", exc_info=True)
            return False

    def move_to_trash(self, fid: int) -> bool:
        with self.lock:
            try:
                row = self.conn.execute("SELECT path FROM files WHERE id = ?", (fid,)).fetchone()
                if not row:
                    logger.warning(f"File not found in database: id={fid}")
                    return False
                src_path = row[0]
                if not config.validate_path(src_path):
                    logger.warning(f"Invalid path for move_to_trash: {src_path}")
                    return False
                if not os.path.exists(src_path):
                    now_ts = time.time()
                    self.conn.execute(
                        "UPDATE files SET status = 'trash', trashed_at = ? WHERE id = ?",
                        (now_ts, fid),
                    )
                    self.conn.commit()
                    logger.info(f"File already missing, marked as trash: id={fid}")
                    return True
                trash_dir = self.get_trash_folder()
                if not trash_dir:
                    root_path = self.get_setting("root_path")
                    if not root_path or not os.path.exists(root_path):
                        root_path = os.getcwd()
                    if config.validate_path(root_path):
                        trash_dir = os.path.join(root_path, config.TRASH_FOLDER_NAME)
                    else:
                        return False
                try:
                    os.makedirs(trash_dir, exist_ok=True)
                except (OSError, IOError) as e:
                    logger.error(f"Failed to create trash directory {trash_dir}: {e}")
                    return False
                fname = os.path.basename(src_path)
                dest_path = os.path.join(trash_dir, fname)
                if os.path.exists(dest_path):
                    base, ext = os.path.splitext(fname)
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    dest_path = os.path.join(trash_dir, f"{base}_{timestamp}{ext}")
                try:
                    shutil.move(src_path, dest_path)
                    logger.info(f"Moved to Trash: {src_path} -> {dest_path}")
                    now_ts = time.time()
                    self.conn.execute(
                        "UPDATE files SET path = ?, status = 'trash', trashed_at = ? WHERE id = ?",
                        (dest_path, now_ts, fid),
                    )
                    self.conn.commit()
                    return True
                except (OSError, IOError, shutil.Error) as e:
                    logger.error(f"Failed to move file to trash {src_path}: {e}")
                    return False
            except sqlite3.Error as e:
                logger.error(f"Database error in move_to_trash for file_id {fid}: {e}")
                return False
            except Exception as e:
                logger.error(f"Unexpected error in move_to_trash for file_id {fid}: {e}", exc_info=True)
                return False

    def get_trash_files(self) -> List[Tuple[int, str, float, str, Optional[float]]]:
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT id, path, mtime, filename, trashed_at FROM files "
                    "WHERE status = 'trash' ORDER BY mtime DESC"
                ).fetchall()
                return [
                    (r[0], r[1], r[2] or 0, r[3] or os.path.basename(r[1]), r[4])
                    for r in rows
                ]
            except sqlite3.Error as e:
                logger.error(f"Failed to get trash files: {e}")
                return []

    def is_permanent_delete_allowed(self, fid: int) -> bool:
        """ゴミ箱行について、退避期間を経過して完全削除してよいか。"""
        if not config.ENFORCE_TRASH_RETENTION_BEFORE_PERMANENT_DELETE:
            return True
        with self.lock:
            row = self.conn.execute(
                "SELECT status, trashed_at FROM files WHERE id = ?", (fid,)
            ).fetchone()
        if not row or row[0] != "trash":
            return False
        trashed_at = row[1]
        if trashed_at is None:
            return True
        elapsed = time.time() - float(trashed_at)
        need = float(config.TRASH_RETENTION_DAYS) * 86400.0
        return elapsed >= need

    def permanent_delete_blocked_reason(self, fid: int) -> Optional[str]:
        """完全削除がブロックされているとき日本語メッセージ、可能なら None。"""
        if not config.ENFORCE_TRASH_RETENTION_BEFORE_PERMANENT_DELETE:
            return None
        with self.lock:
            row = self.conn.execute(
                "SELECT status, trashed_at FROM files WHERE id = ?", (fid,)
            ).fetchone()
        if not row or row[0] != "trash":
            return "ゴミ箱の項目ではありません。"
        trashed_at = row[1]
        if trashed_at is None:
            return None
        elapsed = time.time() - float(trashed_at)
        need = float(config.TRASH_RETENTION_DAYS) * 86400.0
        if elapsed >= need:
            return None
        remain_sec = need - elapsed
        if remain_sec <= 86400:
            hours = max(1, math.ceil(remain_sec / 3600.0))
            tail = f"あとおおよそ {hours} 時間"
        else:
            days = max(1, math.ceil(remain_sec / 86400.0))
            tail = f"あとおおよそ {days} 日"
        return (
            f"安全のため、ゴミ箱に移してから {config.TRASH_RETENTION_DAYS} 日経過するまで完全削除できません。"
            f"（{tail}）"
        )

    def delete_file_record(self, fid: int) -> bool:
        with self.lock:
            try:
                self.conn.execute("DELETE FROM thumbnails WHERE file_id = ?", (fid,))
                self.conn.execute("DELETE FROM files WHERE id = ?", (fid,))
                self.conn.commit()
                return True
            except sqlite3.Error as e:
                logger.error(f"Failed to delete file record id={fid}: {e}")
                return False

    def permanently_delete_file(self, fid: int, force: bool = False) -> bool:
        if not force and not self.is_permanent_delete_allowed(fid):
            logger.warning(f"permanently_delete_file blocked by trash retention: fid={fid}")
            return False
        with self.lock:
            try:
                row = self.conn.execute("SELECT path FROM files WHERE id = ? AND status = 'trash'", (fid,)).fetchone()
                if not row:
                    return False
                path = row[0]
            except sqlite3.Error as e:
                logger.error(f"Database error in permanently_delete_file: {e}")
                return False
        if path and os.path.exists(path) and config.validate_path(path):
            try:
                os.remove(path)
                logger.info(f"Permanently deleted file: {path}")
            except (OSError, IOError) as e:
                logger.error(f"Failed to remove file {path}: {e}")
                return False
        return self.delete_file_record(fid)

    def move_file_returning_dest(self, fid: int, src: str, folder: str) -> Optional[str]:
        """ファイルを folder へ移動し、実際の移動先パスを返す（失敗時は None）。"""
        if not config.validate_path(src) or not config.validate_path(folder):
            return None
        try:
            name = os.path.basename(src)
            dest = os.path.join(folder, name)
            if os.path.abspath(os.path.dirname(src)) == os.path.abspath(folder):
                return src
            if os.path.exists(dest):
                base, ext = os.path.splitext(name)
                dest = os.path.join(folder, f"{base}_{int(time.time())}{ext}")
            shutil.move(src, dest)
            with self.lock:
                self.conn.execute(
                    "UPDATE files SET path = ?, status = 'sorted', trashed_at = NULL WHERE id = ?",
                    (dest, fid),
                )
                self.conn.commit()
            return dest
        except Exception as e:
            logger.error(f"move_file_returning_dest error ({src} -> {folder}): {e}")
            return None

    def restore_moved_file(self, fid: int, current_path: str, original_path: str) -> bool:
        """Undo 用：移動済みファイルを元のパスへ戻し DB を更新する。"""
        if not config.validate_path(current_path) or not config.validate_path(original_path):
            return False
        if not os.path.exists(current_path):
            return False
        try:
            os.makedirs(os.path.dirname(original_path), exist_ok=True)
            target = original_path
            if os.path.exists(target) and os.path.abspath(target) != os.path.abspath(current_path):
                base, ext = os.path.splitext(os.path.basename(original_path))
                target = os.path.join(os.path.dirname(original_path), f"{base}_restored_{int(time.time())}{ext}")
            shutil.move(current_path, target)
            with self.lock:
                cur = self.conn.execute(
                    "UPDATE files SET path = ?, status = 'analyzed' WHERE id = ?",
                    (target, fid),
                )
                if cur.rowcount == 0:
                    # 再スキャンで _AI_* 配下のレコードが除外済みだった場合は再登録する
                    st = os.stat(target)
                    name = os.path.basename(target)
                    ext = os.path.splitext(name)[1].lower()
                    self.conn.execute(
                        "INSERT OR IGNORE INTO files (path, filename, extension, size, mtime, status) "
                        "VALUES (?, ?, ?, ?, ?, 'analyzed')",
                        (target, name, ext, st.st_size, os.path.getmtime(target)),
                    )
                self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"restore_moved_file error ({current_path} -> {original_path}): {e}")
            return False
