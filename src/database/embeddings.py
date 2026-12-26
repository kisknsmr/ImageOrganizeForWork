"""DatabaseManager の部品: AI の画像特徴ベクトル（埋め込み）の保存と読み出し。"""
import logging
import os
import sqlite3
import time
from typing import Callable, List, NamedTuple, Optional, Tuple

from src.utils import AI_PEOPLE_PREFIX, is_in_ai_folder, is_in_skipped_folder, path_under_root

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class SortingPhoto(NamedTuple):
    """自動分類で見る写真 1 枚の記録"""

    id: int
    path: str
    filename: str
    status: str
    #: 仕分けの対象か。False は、もう分けたフォルダに入っている写真（見本に使う）
    is_target: bool
    taken_at: Optional[float]
    taken_source: Optional[str]
    lat: Optional[float]
    lon: Optional[float]
    vector: bytes


class EmbeddingsMixin(DatabaseBase):
    """AI の画像特徴ベクトル（埋め込み）の保存と読み出し"""

    # ------------------------------------------------------------------
    # AI Embeddings（自動カテゴリー発見・分類用）
    # ------------------------------------------------------------------
    def save_embeddings_batch(self, rows: List[Tuple[int, str, int, bytes]]) -> int:
        """(file_id, model_name, dim, vector_bytes) のバッチを保存する。"""
        if not rows:
            return 0
        now_ts = time.time()
        payload = [(fid, model, dim, vec, now_ts) for fid, model, dim, vec in rows]
        with self.lock:
            try:
                self.conn.executemany(
                    """INSERT OR REPLACE INTO file_embeddings
                       (file_id, model_name, dim, vector, updated_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    payload,
                )
                self.conn.commit()
                return len(payload)
            except sqlite3.Error as e:
                logger.error(f"save_embeddings_batch error: {e}")
                return 0

    def _ai_exclusion_rule(self) -> Callable[[str], bool]:
        """AI 自動分類の対象から外すパスかどうかを答える関数を返す（モードの設定で範囲が変わる）。"""
        prefix = self.ai_exclusion_prefix()
        links = self._link_dest_keys() if self.includes_ai_folders() else set()

        def is_excluded(path: str) -> bool:
            return is_in_skipped_folder(path, prefix) or (
                bool(links) and os.path.normcase(os.path.normpath(path)) in links)

        return is_excluded

    def _ai_analysis_rule(self) -> Callable[[str], bool]:
        """
        AI 特徴解析をしない写真のパスかどうかを答える関数を返す。

        もう分けたフォルダの写真は、動かさないが、行き先を決める見本に使うので解析する。
        外すのは、ほかの写真への近道（人物フォルダ・リンク）だけ。
        """
        links = self._link_dest_keys()

        def is_shortcut(path: str) -> bool:
            return is_in_ai_folder(path, AI_PEOPLE_PREFIX) or (
                bool(links) and os.path.normcase(os.path.normpath(path)) in links)

        return is_shortcut

    def get_files_needing_embedding(
        self,
        model_name: str,
        limit: int = 256,
        after_id: int = 0,
        include_videos: bool = False,
    ) -> List[Tuple[int, str, str]]:
        """指定モデルの埋め込みが未計算のファイル (id, path, extension) を返す（既定は画像のみ）。"""
        root_path = self.get_setting("root_path")
        is_shortcut = self._ai_analysis_rule()
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT f.id, f.path, f.extension
                       FROM files f
                       LEFT JOIN file_embeddings e
                         ON f.id = e.file_id AND e.model_name = ?
                       WHERE f.status != 'trash'
                         AND f.id > ?
                         AND e.file_id IS NULL
                       ORDER BY f.id ASC""",
                    (model_name, after_id),
                ).fetchall()
                result: List[Tuple[int, str, str]] = []
                for fid, path, ext in rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_shortcut(path):
                        continue
                    if not include_videos and self._is_video_entry(path, ext):
                        continue
                    result.append((fid, path, ext or ""))
                    if len(result) >= limit:
                        break
                return result
            except sqlite3.Error as e:
                logger.error(f"get_files_needing_embedding error: {e}")
                return []

    def get_embedding_stats(self, model_name: str, include_videos: bool = False) -> dict:
        """
        現在のライブラリに対する AI 埋め込み進捗を返す（既定は画像のみ・動画除外）。

        samples は total のうち、もう分けたフォルダの写真（見本に使うだけで動かさない）の枚数。
        """
        root_path = self.get_setting("root_path")
        is_sorted = self._ai_exclusion_rule()
        is_shortcut = self._ai_analysis_rule()
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT f.path, f.extension, e.file_id, e.dim
                       FROM files f
                       LEFT JOIN file_embeddings e
                         ON f.id = e.file_id AND e.model_name = ?
                       WHERE f.status != 'trash'""",
                    (model_name,),
                ).fetchall()
                total = 0
                embedded = 0
                skipped = 0
                samples = 0
                excluded_ai = 0
                excluded_videos = 0
                for path, ext, eid, dim in rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_shortcut(path):
                        excluded_ai += 1
                        continue
                    if not include_videos and self._is_video_entry(path, ext):
                        excluded_videos += 1
                        continue
                    total += 1
                    if is_sorted(path):
                        samples += 1
                    if eid is not None:
                        if (dim or 0) > 0:
                            embedded += 1
                        else:
                            skipped += 1
                return {
                    "model_name": model_name,
                    "total": total,
                    "embedded": embedded,
                    "skipped": skipped,
                    "pending": max(0, total - embedded - skipped),
                    "samples": samples,
                    "excluded_ai": excluded_ai,
                    "excluded_videos": excluded_videos,
                }
            except sqlite3.Error as e:
                logger.error(f"get_embedding_stats error: {e}")
                return {
                    "model_name": model_name,
                    "total": 0,
                    "embedded": 0,
                    "skipped": 0,
                    "pending": 0,
                    "samples": 0,
                    "excluded_ai": 0,
                    "excluded_videos": 0,
                }

    def load_embeddings_raw(
        self,
        model_name: str,
        only_unsorted: bool = False,
        include_videos: bool = False,
    ) -> List[Tuple[int, str, str, str, float, int, str, bytes]]:
        """埋め込み済みファイル (id, path, filename, extension, mtime, size, status, vector) を返す。"""
        root_path = self.get_setting("root_path")
        is_excluded = self._ai_exclusion_rule()
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT f.id, f.path, f.filename, f.extension, f.mtime, f.size, f.status, e.vector
                       FROM files f
                       INNER JOIN file_embeddings e
                         ON f.id = e.file_id AND e.model_name = ?
                       WHERE f.status != 'trash'
                         AND e.dim > 0
                       ORDER BY f.id ASC""",
                    (model_name,),
                ).fetchall()
                result = []
                for row in rows:
                    path = row[1]
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_excluded(path):
                        continue
                    if not include_videos and self._is_video_entry(path, row[3]):
                        continue
                    if only_unsorted and row[6] == "sorted":
                        continue
                    result.append(row)
                return result
            except sqlite3.Error as e:
                logger.error(f"load_embeddings_raw error: {e}")
                return []

    def load_sorting_photos(self, model_name: str, include_videos: bool = False) -> List[SortingPhoto]:
        """
        AI の特徴がある写真を、撮影日時と位置つきで返す。もう分けたフォルダの写真も含む。

        人物フォルダの写真は、ほかの場所にある写真への近道なので含めない。
        """
        root_path = self.get_setting("root_path")
        is_excluded = self._ai_exclusion_rule()
        links = self._link_dest_keys()
        with self.lock:
            rows = self.conn.execute(
                """SELECT f.id, f.path, f.filename, f.status, f.extension,
                          x.taken_at, x.taken_source, x.lat, x.lon, e.vector
                   FROM files f
                   INNER JOIN file_embeddings e ON f.id = e.file_id AND e.model_name = ? AND e.dim > 0
                   LEFT JOIN file_exif x ON f.id = x.file_id
                   WHERE f.status != 'trash'
                   ORDER BY f.id""",
                (model_name,),
            ).fetchall()
        photos = []
        for fid, path, name, status, ext, taken_at, taken_source, lat, lon, vector in rows:
            if root_path and not path_under_root(path, root_path):
                continue
            if is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                continue
            if links and os.path.normcase(os.path.normpath(path)) in links:
                continue
            if not include_videos and self._is_video_entry(path, ext):
                continue
            photos.append(SortingPhoto(fid, path, name or os.path.basename(path), status, not is_excluded(path),
                                       taken_at, taken_source, lat, lon, vector))
        return photos

    def clear_embeddings(self, model_name: Optional[str] = None) -> int:
        """保存済みの埋め込みをクリアする。"""
        with self.lock:
            try:
                if model_name:
                    cur = self.conn.execute("DELETE FROM file_embeddings WHERE model_name = ?", (model_name,))
                else:
                    cur = self.conn.execute("DELETE FROM file_embeddings")
                self.conn.commit()
                return cur.rowcount
            except sqlite3.Error as e:
                logger.error(f"clear_embeddings error: {e}")
                return 0
