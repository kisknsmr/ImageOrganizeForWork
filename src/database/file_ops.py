"""DatabaseManager の部品: ファイルの移動・ゴミ箱・完全削除・元に戻す。"""
import logging
import math
import os
import sqlite3
import time
from typing import List, Optional, Tuple

from src.config import config
from src.utils import is_in_skipped_folder, move_without_overwrite

from .base import DatabaseBase

logger = logging.getLogger(__name__)

#: ゴミ箱から出した写真に残さない記録
_FORGET_TRASH = "trashed_at = NULL, trashed_from = NULL, trashed_status = NULL"

#: 移動を取り消した写真の status。解析が済んでいない写真を「解析済み」にしない
_STATUS_AFTER_RETURN = (
    "CASE WHEN ? THEN 'sorted' WHEN analyzed_at IS NULL THEN 'unprocessed' ELSE 'analyzed' END"
)


class FileOpsMixin(DatabaseBase):
    """ファイルの移動・ゴミ箱・完全削除・元に戻す"""

    def _path_used_by_other(self, path: str, fid: int) -> bool:
        """そのパスを別の写真の記録が使っているか（path 列は重複を許さない）。"""
        with self.lock:
            return self.conn.execute(
                "SELECT 1 FROM files WHERE path = ? AND id != ?", (path, fid)).fetchone() is not None

    def _move_on_disk(self, fid: int, src: str, folder: str, filename: Optional[str] = None) -> str:
        """上書きせずに移動して移動先を返す。DB の更新まで self.lock を持ったまま呼ぶこと。"""
        return move_without_overwrite(
            src, folder, filename, taken=lambda path: self._path_used_by_other(path, fid))

    def move_file_to_folder(self, fid: int, src: str, folder: str) -> bool:
        if not config.validate_path(src) or not config.validate_path(folder):
            logger.warning(f"Invalid path for move_file_to_folder: src={src}, folder={folder}")
            return False
        try:
            if os.path.abspath(os.path.dirname(src)) == os.path.abspath(folder):
                return True
            with self.lock:
                dest = self._move_on_disk(fid, src, folder)
                try:
                    self.conn.execute(
                        f"UPDATE files SET path = ?, status = 'sorted', {_FORGET_TRASH} WHERE id = ?",
                        (dest, fid),
                    )
                    self.conn.commit()
                except sqlite3.Error as db_error:
                    logger.error(f"Failed to update DB after file move: {db_error}")
                    return False
            return True
        except OSError as e:
            logger.error(f"Failed to move file {src} to {folder}: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error moving file {src} to {folder}: {e}", exc_info=True)
            return False

    def move_to_trash(self, fid: int) -> bool:
        with self.lock:
            try:
                row = self.conn.execute("SELECT path, status FROM files WHERE id = ?", (fid,)).fetchone()
                if not row:
                    logger.warning(f"File not found in database: id={fid}")
                    return False
                src_path, status = row
                if status == "trash":
                    return True  # もう入っている。動かし直すと、元の場所の記録が消えてしまう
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
                try:
                    dest_path = self._move_on_disk(fid, src_path, trash_dir)
                    logger.info(f"Moved to Trash: {src_path} -> {dest_path}")
                    now_ts = time.time()
                    self.conn.execute(
                        "UPDATE files SET path = ?, status = 'trash', trashed_at = ?, "
                        "trashed_from = ?, trashed_status = ? WHERE id = ?",
                        (dest_path, now_ts, src_path, status, fid),
                    )
                    self.conn.commit()
                    return True
                except OSError as e:
                    logger.error(f"Failed to move file to trash {src_path}: {e}")
                    return False
            except sqlite3.Error as e:
                logger.error(f"Database error in move_to_trash for file_id {fid}: {e}")
                return False
            except Exception as e:
                logger.error(f"Unexpected error in move_to_trash for file_id {fid}: {e}", exc_info=True)
                return False

    def restore_from_trash(self, fid: int) -> bool:
        """
        ゴミ箱の写真を、捨てる前の場所へ戻す。同名の別の写真があるときは、名前を変えて並べる。

        元の場所の記録が無い写真（この機能ができる前に捨てたもの）は戻さず、False を返す。
        """
        with self.lock:
            row = self.conn.execute(
                "SELECT path, trashed_from, trashed_status FROM files WHERE id = ? AND status = 'trash'",
                (fid,)).fetchone()
            if not row or not row[1]:
                return False
            current, original, status = row
            if not config.validate_path(current) or not config.validate_path(original):
                return False
            home, name = os.path.split(original)
            try:
                os.makedirs(home, exist_ok=True)
                dest = self._move_on_disk(fid, current, home, name)
                self.conn.execute(
                    f"UPDATE files SET path = ?, status = ?, {_FORGET_TRASH} WHERE id = ?",
                    (dest, status or "unprocessed", fid))
                self.conn.commit()
            except (OSError, sqlite3.Error) as e:
                logger.error(f"Failed to restore {current} -> {original}: {e}")
                return False
        return True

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
            if os.path.abspath(os.path.dirname(src)) == os.path.abspath(folder):
                return src
            with self.lock:
                dest = self._move_on_disk(fid, src, folder)
                self.conn.execute(
                    f"UPDATE files SET path = ?, status = 'sorted', {_FORGET_TRASH} WHERE id = ?",
                    (dest, fid),
                )
                self.conn.commit()
            return dest
        except Exception as e:
            logger.error(f"move_file_returning_dest error ({src} -> {folder}): {e}")
            return None

    def _locate_moved_file(self, fid: int, moved_to: str) -> Optional[Tuple[int, str]]:
        """移動した写真の (ID, 今の場所) を返す。取り違えの恐れがあるとき・見つからないときは None。"""
        with self.lock:
            row = self.conn.execute("SELECT path, status FROM files WHERE id = ?", (fid,)).fetchone()
            if row is None:
                # 再取り込みで記録が作り直され、ID が変わっている写真は、場所で見つける
                same_place = self.conn.execute(
                    "SELECT id FROM files WHERE path = ? AND status != 'trash'", (moved_to,)).fetchone()
                if same_place:
                    fid = same_place[0]
            elif row[1] == "trash":
                return None
            elif row[0] and os.path.exists(row[0]):
                return fid, row[0]
            elif self._path_used_by_other(moved_to, fid):
                return None
        return (fid, moved_to) if os.path.exists(moved_to) else None

    def restore_moved_file(self, fid: int, current_path: str, original_path: str) -> bool:
        """
        Undo 用：移動済みファイルを元のパスへ戻し DB を更新する。

        current_path は移動した時点の場所。そのあとで動かし直した写真もあり、同じ場所に同名の別の写真が
        入っていることもあるため、DB が知っている今の場所を優先する。
        """
        found = self._locate_moved_file(fid, current_path)
        if found is None:
            return False
        fid, current_path = found
        if not config.validate_path(current_path) or not config.validate_path(original_path):
            return False
        try:
            home, name = os.path.split(original_path)
            os.makedirs(home, exist_ok=True)
            # 別の分類フォルダへ戻る場合（再分類の取り消し）は、仕分け済みのまま
            in_ai_folder = is_in_skipped_folder(original_path, config.AI_FOLDER_PREFIX)
            with self.lock:
                target = original_path
                if os.path.abspath(target) != os.path.abspath(current_path):
                    if os.path.exists(target) or self._path_used_by_other(target, fid):
                        base, ext = os.path.splitext(name)
                        name = f"{base}_restored{ext}"
                    target = self._move_on_disk(fid, current_path, home, name)
                cur = self.conn.execute(
                    f"UPDATE files SET path = ?, status = {_STATUS_AFTER_RETURN} WHERE id = ?",
                    (target, in_ai_folder, fid),
                )
                if cur.rowcount == 0:
                    # 再スキャンで _AI_* 配下のレコードが除外済みだった場合は再登録する
                    st = os.stat(target)
                    name = os.path.basename(target)
                    ext = os.path.splitext(name)[1].lower()
                    self.conn.execute(
                        "INSERT OR IGNORE INTO files (path, filename, extension, size, mtime, status) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (target, name, ext, st.st_size, st.st_mtime,
                         "sorted" if in_ai_folder else "unprocessed"),
                    )
                self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"restore_moved_file error ({current_path} -> {original_path}): {e}")
            return False
