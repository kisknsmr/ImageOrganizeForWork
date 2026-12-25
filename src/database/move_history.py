"""DatabaseManager の部品: 移動履歴（まとめて元に戻すための記録）。"""
import logging
import os
import sqlite3
import time
from typing import List, Set, Tuple

from src.config import config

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

    def get_recent_move_batches(self, limit: int = 10, name_prefix: str = "") -> List[dict]:
        """直近の移動バッチ一覧を返す（name_prefix を渡すと、その文字で始まるフォルダへの移動だけ）。"""
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT batch_id, COUNT(*) AS cnt, MAX(created_at) AS ts,
                              GROUP_CONCAT(DISTINCT category_name) AS cats,
                              MIN(dest_path) AS sample_dest
                       FROM move_history
                       WHERE substr(COALESCE(category_name, ''), 1, ?) = ?
                       GROUP BY batch_id
                       ORDER BY ts DESC
                       LIMIT ?""",
                    (len(name_prefix), name_prefix, limit),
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

    def forget_undone_moves(self, batch_id: str, file_ids: List[int]) -> int:
        """
        元に戻せた写真の履歴だけを消す（戻せなかった写真の履歴は、やり直せるように残す）。

        そのバッチより後に動かした履歴も一緒に消す。最初の場所まで戻った写真には不要で、
        残すと、後のバッチを取り消したときに途中の分類フォルダへ逆戻りするため。
        ほかのバッチが作ったリンク（__LINK__）の履歴は、リンクが残っているので消さない。
        """
        removed = 0
        with self.lock:
            try:
                first = self.conn.execute(
                    "SELECT MIN(id) FROM move_history WHERE batch_id = ?", (batch_id,)).fetchone()[0]
                if first is None:
                    return 0
                for start in range(0, len(file_ids), config.BATCH_SIZE_DELETE):
                    chunk = file_ids[start:start + config.BATCH_SIZE_DELETE]
                    marks = ",".join("?" for _ in chunk)
                    removed += self.conn.execute(
                        f"DELETE FROM move_history WHERE id >= ? AND file_id IN ({marks}) "
                        f"AND (batch_id = ? OR src_path != '__LINK__')",
                        [first, *chunk, batch_id]).rowcount
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"forget_undone_moves error: {e}")
        return removed

    def _link_dest_keys(self) -> Set[str]:
        """近道（リンク・コピー）として作ったファイルのパス一覧。同じ写真を二重に扱わないために使う。"""
        with self.lock:
            rows = self.conn.execute(
                "SELECT dest_path FROM move_history WHERE src_path = '__LINK__'").fetchall()
        return {os.path.normcase(os.path.normpath(path)) for (path,) in rows if path}

    def delete_move_batch(self, batch_id: str) -> int:
        with self.lock:
            try:
                cur = self.conn.execute("DELETE FROM move_history WHERE batch_id = ?", (batch_id,))
                self.conn.commit()
                return cur.rowcount
            except sqlite3.Error as e:
                logger.error(f"delete_move_batch error: {e}")
                return 0
