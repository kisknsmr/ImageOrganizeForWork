"""DatabaseManager の部品: 移動履歴（まとめて元に戻すための記録）。"""
import logging
import os
import sqlite3
import time
from typing import List, Tuple

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class MoveHistoryMixin(DatabaseBase):
    """移動履歴（まとめて元に戻すための記録）"""

    # ------------------------------------------------------------------
    # Move History（カテゴリー移動の Undo 履歴）
    # ------------------------------------------------------------------
    def record_move_history(
        self,
        batch_id: str,
        moves: List[Tuple[int, str, str, str]],
    ) -> int:
        """(file_id, src_path, dest_path, category_name) を移動履歴へ記録する。"""
        if not moves:
            return 0
        now_ts = time.time()
        payload = [(batch_id, fid, src, dst, cat, now_ts) for fid, src, dst, cat in moves]
        with self.lock:
            try:
                self.conn.executemany(
                    """INSERT INTO move_history
                       (batch_id, file_id, src_path, dest_path, category_name, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    payload,
                )
                self.conn.commit()
                return len(payload)
            except sqlite3.Error as e:
                logger.error(f"record_move_history error: {e}")
                return 0

    def get_recent_move_batches(self, limit: int = 10) -> List[dict]:
        """直近のカテゴリー移動バッチ一覧を返す。"""
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT batch_id, COUNT(*) AS cnt, MAX(created_at) AS ts,
                              GROUP_CONCAT(DISTINCT category_name) AS cats,
                              MIN(dest_path) AS sample_dest
                       FROM move_history
                       GROUP BY batch_id
                       ORDER BY ts DESC
                       LIMIT ?""",
                    (limit,),
                ).fetchall()
                batches: List[dict] = []
                for r in rows:
                    cats = [c for c in (r[3] or "").split(",") if c]
                    sample_dest = r[4] or ""
                    dest_dir = ""
                    if sample_dest:
                        folder_dir = os.path.dirname(sample_dest)
                        dest_dir = folder_dir if len(cats) <= 1 else os.path.dirname(folder_dir)
                    batches.append(
                        {
                            "batch_id": r[0],
                            "count": r[1],
                            "created_at": r[2],
                            "categories": cats,
                            "destination_dir": dest_dir,
                        }
                    )
                return batches
            except sqlite3.Error as e:
                logger.error(f"get_recent_move_batches error: {e}")
                return []

    def get_move_batch_items(self, batch_id: str) -> List[Tuple[int, str, str, str]]:
        """指定バッチの移動明細 (file_id, src_path, dest_path, category_name) を返す。"""
        with self.lock:
            try:
                return self.conn.execute(
                    """SELECT file_id, src_path, dest_path, category_name
                       FROM move_history
                       WHERE batch_id = ?
                       ORDER BY id DESC""",
                    (batch_id,),
                ).fetchall()
            except sqlite3.Error as e:
                logger.error(f"get_move_batch_items error: {e}")
                return []

    def delete_move_batch(self, batch_id: str) -> int:
        with self.lock:
            try:
                cur = self.conn.execute("DELETE FROM move_history WHERE batch_id = ?", (batch_id,))
                self.conn.commit()
                return cur.rowcount
            except sqlite3.Error as e:
                logger.error(f"delete_move_batch error: {e}")
                return 0
