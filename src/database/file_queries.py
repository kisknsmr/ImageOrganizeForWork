"""DatabaseManager の部品: ファイル一覧・統計・フォルダの木の取得。"""
import logging
import os
import sqlite3
from typing import Any, List, Optional, Tuple

from src.config import config
from src.utils import path_under_root

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class FileQueriesMixin(DatabaseBase):
    """ファイル一覧・統計・フォルダの木の取得"""

    @staticmethod
    def _content_type_for_extension(extension: str) -> str:
        ext = (extension or "").lower()
        if not ext.startswith("."):
            ext = f".{ext}"
        if ext in config.VIDEO_EXTENSIONS:
            return "video"
        return "image"

    def _row_to_file_dict(self, row: Tuple) -> dict:
        (fid, path, filename, extension, size, mtime, status, hash_value, p_hash,
         blur_score, full_hash, trashed_at, triage_status, trashed_from) = row
        return {
            "id": fid,
            "path": path,
            "filename": filename,
            "extension": extension,
            "size": size,
            "mtime": mtime,
            "status": status,
            "hash_value": hash_value,
            "p_hash": p_hash,
            "blur_score": blur_score,
            "full_hash": full_hash,
            "quality_score": None,
            "content_type": self._content_type_for_extension(extension),
            "triage_status": triage_status,
            "trashed_from": trashed_from,
            "is_best_in_group": False,
            "scan_phase": None,
        }

    _FILE_COLUMNS = (
        "id, path, filename, extension, size, mtime, status, hash_value, p_hash, "
        "blur_score, full_hash, trashed_at, triage_status, trashed_from"
    )

    def get_file_by_id(self, fid: int) -> Optional[dict]:
        with self.lock:
            try:
                row = self.conn.execute(
                    f"SELECT {self._FILE_COLUMNS} FROM files WHERE id = ?", (fid,)
                ).fetchone()
            except sqlite3.Error as e:
                logger.error(f"Failed to get file by id {fid}: {e}")
                return None
        return self._row_to_file_dict(row) if row else None

    def get_library_stats(self) -> dict:
        """
        現在の root_path 配下のファイルのみを集計する。
        過去に別フォルダをスキャンした行が残っていても、現在のライブラリ（root_path）の
        件数と一致しない表示にならないよう、root_path が設定されていればそれで絞り込む。
        """
        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT path, status, triage_status, analyzed_at FROM files").fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get library stats: {e}")
                return {"total": 0, "analyzed": 0, "unprocessed": 0, "triaged": 0, "trashed": 0,
                        "root_path": root_path}
        total = analyzed = unprocessed = triaged = trashed = 0
        for path, status, triage_status, analyzed_at in rows:
            # ゴミ箱はライブラリ横断で 1 つ（root_path の外にある）ため、
            # root で絞らずに全件数える。Trash ページの表示件数と一致させる。
            if status == "trash":
                trashed += 1
                continue
            if root_path and not path_under_root(path, root_path):
                continue
            # total は現在のライブラリの「ゴミ箱以外」の件数（total == analyzed + unprocessed）
            total += 1
            if analyzed_at is None:
                unprocessed += 1
            else:
                analyzed += 1
            if triage_status is not None:
                triaged += 1
        return {
            "total": total,
            "analyzed": analyzed,
            "unprocessed": unprocessed,
            "triaged": triaged,
            "trashed": trashed,
            "root_path": root_path,
        }

    def get_files_page(
        self,
        page: int = 1,
        limit: int = 100,
        triage_status: Optional[str] = None,
        include_trash: bool = False,
        content_type: Optional[str] = None,
        status: Optional[str] = None,
        untriaged_only: bool = False,
    ) -> dict:
        clauses: List[str] = []
        params: List[Any] = []
        if not include_trash:
            clauses.append("status != 'trash'")
        if status:
            clauses.append("status = ?")
            params.append(status)
        if triage_status:
            clauses.append("triage_status = ?")
            params.append(triage_status)
        if untriaged_only:
            clauses.append("triage_status IS NULL")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    f"SELECT {self._FILE_COLUMNS} FROM files {where_sql} ORDER BY id ASC", params
                ).fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get files page: {e}")
                return {"page": page, "limit": limit, "total": 0, "items": []}
        items = [self._row_to_file_dict(row) for row in rows]
        if root_path:
            # ゴミ箱行は root_path の外（既定 ~/PhotoSortX_Trash）へ移動済みなので
            # root で絞ると必ず全滅する。ゴミ箱はライブラリ横断で 1 つなので除外しない。
            items = [item for item in items
                     if item["status"] == "trash" or path_under_root(item["path"], root_path)]
        if content_type:
            items = [item for item in items if item["content_type"] == content_type]
        total = len(items)
        start = (page - 1) * limit
        return {"page": page, "limit": limit, "total": total, "items": items[start:start + limit]}

    def get_browse_page(self, folder: str, state: str = "all", search: str = "",
                        page: int = 1, limit: int = 100) -> dict:
        """
        1 つのフォルダ（中のフォルダも含む）の写真を、撮った順に返す。

        state は判定での絞り込み（all / none / keep / discard / skip）。items は 1 ページぶんだけだが、
        ids は全ページぶん返す（1 枚ずつ見る画面と、残りをまとめて決めるときに使う）。
        """
        columns = ", ".join(f"f.{name.strip()}" for name in self._FILE_COLUMNS.split(","))
        with self.lock:
            rows = self.conn.execute(
                f"SELECT NULLIF(x.taken_at, 0), {columns} "
                "FROM files f LEFT JOIN file_exif x ON x.file_id = f.id "
                "WHERE f.status != 'trash' ORDER BY COALESCE(NULLIF(x.taken_at, 0), f.mtime), f.id"
            ).fetchall()
        needle = search.strip().lower()
        path_at = 2  # 撮影日時, id, path の順
        root = self.get_setting("root_path") or folder
        shown = []
        counts = {"all": 0, "none": 0, "keep": 0, "discard": 0, "skip": 0}
        judged_at = 1 + self._FILE_COLUMNS.replace(" ", "").split(",").index("triage_status")
        for row in rows:
            if not path_under_root(row[path_at], folder):
                continue
            if needle and needle not in os.path.relpath(row[path_at], root).lower():
                continue
            judged = row[judged_at] or "none"
            counts["all"] += 1
            counts[judged] += 1
            if state in ("all", judged):
                shown.append(row)
        start = (page - 1) * limit
        return {
            "page": page, "limit": limit, "total": len(shown), "counts": counts,
            "ids": [row[1] for row in shown],
            "items": [{**self._row_to_file_dict(row[1:]), "taken_at": row[0]} for row in shown[start:start + limit]],
        }

    def get_browse_folders(self) -> List[dict]:
        """写真が直接入っているフォルダごとの、全部の枚数と、まだ判定していない枚数。"""
        root_path = self.get_setting("root_path")
        with self.lock:
            rows = self.conn.execute(
                "SELECT path, triage_status IS NULL FROM files WHERE status != 'trash'").fetchall()
        folders: dict = {}
        for path, left in rows:
            if root_path and not path_under_root(path, root_path):
                continue
            name = os.path.normpath(os.path.dirname(path))
            entry = folders.setdefault(name, {"path": name, "total": 0, "remaining": 0})
            entry["total"] += 1
            entry["remaining"] += left
        return [folders[name] for name in sorted(folders)]

    def get_all_files(self):
        with self.lock:
            return [r[0] for r in
                    self.conn.execute("SELECT path FROM files WHERE status != 'trash' ORDER BY mtime DESC").fetchall()]

    def get_all_files_with_info(self, scoped_to_root: bool = True):
        """
        (id, path, timestamp) の一覧を撮影時刻順で返す。

        timestamp は撮影日時。まだ読み取っていない写真だけ、ファイルの更新日時を使う
        （更新日時はコピーや移動で変わるため、撮った日とずれることがある）。

        既定では現在の root_path 配下のみ。スマート整理は実ファイルを移動するため、
        過去に別フォルダをスキャンした行を巻き込むと他ライブラリのファイルまで動いてしまう。
        """
        root_path = self.get_setting("root_path") if scoped_to_root else None
        with self.lock:
            rows = self.conn.execute(
                """SELECT f.id, f.path, COALESCE(NULLIF(x.taken_at, 0), f.mtime) AS taken
                   FROM files f LEFT JOIN file_exif x ON x.file_id = f.id
                   WHERE f.status != 'trash' ORDER BY taken ASC"""
            ).fetchall()
        return [{'id': r[0], 'path': r[1], 'timestamp': r[2]} for r in rows
                if not root_path or path_under_root(r[1], root_path)]

    def get_files_in_folder(self, folder: str) -> List[Tuple[int, str, int, float]]:
        """指定フォルダ直下のファイルを取得 (id, path, size, mtime)"""
        with self.lock:
            rows = self.conn.execute(
                "SELECT id, path, size, mtime FROM files WHERE status != 'trash' ORDER BY mtime DESC"
            ).fetchall()
            folder_norm = os.path.normpath(folder)
            return [(r[0], r[1], r[2], r[3]) for r in rows
                    if os.path.normpath(os.path.dirname(r[1])) == folder_norm]

    def get_folder_tree(self, scoped_to_root: bool = True) -> dict:
        """
        ファイルのパスからフォルダ → ファイル数のマップを構築する。

        既定では現在の root_path 配下のみを対象にする。スコープしないと
        過去にスキャンした別ライブラリのフォルダまで移動先候補に現れる。
        """
        root_path = self.get_setting("root_path") if scoped_to_root else None
        with self.lock:
            rows = self.conn.execute(
                "SELECT path FROM files WHERE status != 'trash'"
            ).fetchall()
        # フォルダ → ファイル数をカウント
        folder_counts: dict = {}
        for (path,) in rows:
            if root_path and not path_under_root(path, root_path):
                continue
            d = os.path.normpath(os.path.dirname(path))
            folder_counts[d] = folder_counts.get(d, 0) + 1
        return folder_counts

    def get_analyzed_files_unsorted(self, limit=100):
        with self.lock:
            return self.conn.execute("SELECT id, path, p_hash FROM files WHERE status = 'analyzed' LIMIT ?", (limit,)).fetchall()

    def get_file_status(self, fid: int) -> Optional[str]:
        """ファイルIDからステータスを取得。存在しない場合はNone。"""
        with self.lock:
            try:
                row = self.conn.execute("SELECT status FROM files WHERE id = ?", (fid,)).fetchone()
                return row[0] if row else None
            except sqlite3.Error as e:
                logger.error(f"get_file_status error (id={fid}): {e}")
                return None

    def get_file_id_by_path(self, path: str) -> int:
        """パスからファイルIDを取得。存在しない場合は0。"""
        with self.lock:
            try:
                row = self.conn.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchone()
                return row[0] if row else 0
            except sqlite3.Error as e:
                logger.error(f"get_file_id_by_path error: {e}")
                return 0

    def get_non_trash_files_raw(self) -> List[Tuple[int, str, int]]:
        """ゴミ箱以外の全ファイル (id, path, size) を取得。"""
        with self.lock:
            try:
                return self.conn.execute(
                    "SELECT id, path, size FROM files WHERE status != 'trash'"
                ).fetchall()
            except sqlite3.Error as e:
                logger.error(f"get_non_trash_files_raw error: {e}")
                return []
