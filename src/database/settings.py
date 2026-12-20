"""DatabaseManager の部品: 設定値・ゴミ箱フォルダ・サムネイルの保存と取得。"""
import logging
import sqlite3
from typing import Any, Optional

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class SettingsMixin(DatabaseBase):
    """設定値・ゴミ箱フォルダ・サムネイルの保存と取得"""

    def set_setting(self, key: str, value: Any) -> None:
        with self.lock:
            try:
                self.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Failed to set setting {key}: {e}")
                raise

    def get_setting(self, key: str) -> Optional[str]:
        with self.lock:
            try:
                row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
                return row[0] if row else None
            except sqlite3.Error as e:
                logger.error(f"Failed to get setting {key}: {e}")
                return None

    def get_trash_folder(self) -> Optional[str]:
        return self.get_setting("trash_folder")

    def set_trash_folder(self, path: str) -> None:
        self.set_setting("trash_folder", path)

    def save_thumbnail(self, fid: int, data: bytes) -> None:
        with self.lock:
            try:
                self.conn.execute("INSERT OR REPLACE INTO thumbnails (file_id, data) VALUES (?, ?)", (fid, data))
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Failed to save thumbnail for file_id {fid}: {e}")

    def get_thumbnail(self, fid: int) -> Optional[bytes]:
        with self.lock:
            try:
                row = self.conn.execute("SELECT data FROM thumbnails WHERE file_id = ?", (fid,)).fetchone()
                return row[0] if row else None
            except sqlite3.Error as e:
                logger.error(f"Failed to get thumbnail for file_id {fid}: {e}")
                return None
