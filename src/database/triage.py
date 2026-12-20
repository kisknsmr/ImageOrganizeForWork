"""DatabaseManager の部品: トリアージ（残す・捨てる・後で）の記録。"""
import logging
import sqlite3
from typing import List, Optional, Tuple

from src.utils import path_under_root

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class TriageMixin(DatabaseBase):
    """トリアージ（残す・捨てる・後で）の記録"""

    def get_next_triage_file(self, after_id: int = 0) -> Optional[dict]:
        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    f"SELECT {self._FILE_COLUMNS} FROM files "
                    "WHERE id > ? AND status != 'trash' AND triage_status IS NULL "
                    "ORDER BY id ASC",
                    (after_id,),
                ).fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get next triage file after {after_id}: {e}")
                return None
        for row in rows:
            item = self._row_to_file_dict(row)
            if not root_path or path_under_root(item["path"], root_path):
                return item
        return None

    def update_triage_status(self, fid: int, action: Optional[str]) -> bool:
        if action is not None and action not in {"keep", "discard", "skip"}:
            return False
        with self.lock:
            try:
                cur = self.conn.execute(
                    "UPDATE files SET triage_status = ? WHERE id = ?", (action, fid)
                )
                self.conn.commit()
                return cur.rowcount > 0
            except sqlite3.Error as e:
                logger.error(f"Failed to update triage status for {fid}: {e}")
                return False

    def batch_update_triage_status(self, items: List[Tuple[int, Optional[str]]]) -> int:
        updated = 0
        for fid, action in items:
            if self.update_triage_status(fid, action):
                updated += 1
        return updated
