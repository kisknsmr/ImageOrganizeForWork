"""DatabaseManager の部品: 設定値・ゴミ箱フォルダ・サムネイルの保存と取得。"""
import logging
import sqlite3
from typing import Any, Optional

from src.config import config
from src.utils import AI_PEOPLE_PREFIX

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

    def includes_ai_folders(self) -> bool:
        """開発者モード: AI が分類した _AI_ フォルダも、取り込みと AI 自動分類の対象にするか（既定は OFF）。"""
        return self.get_setting("include_ai_folders") == "1"

    def set_include_ai_folders(self, enabled: bool) -> None:
        self.set_setting("include_ai_folders", "1" if enabled else "0")

    def ai_exclusion_prefix(self) -> str:
        """
        対象から外すフォルダの名前の先頭部分。

        モードが ON でも _AI_人物_ フォルダは外す。中身は元の写真への近道（リンク）で、
        対象にすると同じ写真を二重に数えてしまうため。
        """
        return AI_PEOPLE_PREFIX if self.includes_ai_folders() else config.AI_FOLDER_PREFIX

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
