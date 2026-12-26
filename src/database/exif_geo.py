"""DatabaseManager の部品: 撮影日時・GPS（EXIF）と地名キャッシュ。"""
import logging
import os
import sqlite3
import time
from typing import List, Optional, Tuple

from src.utils import is_in_ai_folder, path_under_root

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class ExifGeoMixin(DatabaseBase):
    """撮影日時・GPS（EXIF）と地名キャッシュ"""

    # ------------------------------------------------------------------
    # Phase 3: EXIF 撮影日時・GPS キャッシュ & フォルダリリンク（クロス分類用）
    # ------------------------------------------------------------------
    def save_file_exif_batch(
        self,
        rows: List[Tuple[int, Optional[float], str, Optional[float], Optional[float]]],
    ) -> int:
        """(file_id, taken_at, taken_source, lat, lon) を一括保存する。"""
        if not rows:
            return 0
        now_ts = time.time()
        payload = [(fid, taken_at, src, lat, lon, now_ts) for fid, taken_at, src, lat, lon in rows]
        with self.lock:
            try:
                self.conn.executemany(
                    """INSERT OR REPLACE INTO file_exif
                       (file_id, taken_at, taken_source, lat, lon, scanned_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    payload,
                )
                self.conn.commit()
                return len(payload)
            except sqlite3.Error as e:
                logger.error(f"save_file_exif_batch error: {e}")
                return 0

    def get_exif_scan_stats(self, include_videos: bool = False) -> dict:
        """現在のライブラリ全体（_AI_* 含む、_AI_人物_* は除外）の EXIF 取得進捗を返す。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT f.path, f.extension, x.file_id, x.lat
                       FROM files f
                       LEFT JOIN file_exif x ON f.id = x.file_id
                       WHERE f.status != 'trash'"""
                ).fetchall()
                total = 0
                scanned = 0
                with_gps = 0
                excluded_videos = 0
                for path, ext, xid, lat in rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                        continue
                    if not include_videos and self._is_video_entry(path, ext):
                        excluded_videos += 1
                        continue
                    total += 1
                    if xid is not None:
                        scanned += 1
                        if lat is not None:
                            with_gps += 1
                return {
                    "total": total,
                    "scanned": scanned,
                    "pending": max(0, total - scanned),
                    "with_gps": with_gps,
                    "excluded_videos": excluded_videos,
                }
            except sqlite3.Error as e:
                logger.error(f"get_exif_scan_stats error: {e}")
                return {
                    "total": 0,
                    "scanned": 0,
                    "pending": 0,
                    "with_gps": 0,
                    "excluded_videos": 0,
                }

    def get_files_needing_exif(
        self,
        limit: int = 256,
        after_id: int = 0,
        include_videos: bool = False,
    ) -> List[Tuple[int, str, str, str, float]]:
        """EXIF 未取得のファイル (id, path, filename, extension, mtime) を返す。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT f.id, f.path, f.filename, f.extension, f.mtime
                       FROM files f
                       LEFT JOIN file_exif x ON f.id = x.file_id
                       WHERE f.status != 'trash'
                         AND f.id > ?
                         AND x.file_id IS NULL
                       ORDER BY f.id ASC""",
                    (after_id,),
                ).fetchall()
                result: List[Tuple[int, str, str, str, float]] = []
                for fid, path, fname, ext, mtime in rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                        continue
                    if not include_videos and self._is_video_entry(path, ext):
                        continue
                    result.append((fid, path, fname or os.path.basename(path), ext or "", float(mtime or 0.0)))
                    if len(result) >= limit:
                        break
                return result
            except sqlite3.Error as e:
                logger.error(f"get_files_needing_exif error: {e}")
                return []

    def get_files_with_exif_in_scope(self, include_videos: bool = False) -> List[dict]:
        """ライブラリ全体（_AI_* 含む、_AI_人物_* 除外）のファイル＋EXIF 情報を返す。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT f.id, f.path, f.filename, f.extension, f.mtime, f.size,
                              x.taken_at, x.taken_source, x.lat, x.lon
                       FROM files f
                       LEFT JOIN file_exif x ON f.id = x.file_id
                       WHERE f.status != 'trash'"""
                ).fetchall()
                out: List[dict] = []
                for fid, path, fname, ext, mtime, size, taken_at, taken_src, lat, lon in rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                        continue
                    if not include_videos and self._is_video_entry(path, ext):
                        continue
                    out.append(
                        {
                            "id": fid,
                            "path": path,
                            "filename": fname or os.path.basename(path),
                            "extension": ext or "",
                            "mtime": float(mtime or 0.0),
                            "size": int(size or 0),
                            "taken_at": float(taken_at) if taken_at is not None else None,
                            "taken_source": taken_src,
                            "lat": float(lat) if lat is not None else None,
                            "lon": float(lon) if lon is not None else None,
                        }
                    )
                return out
            except sqlite3.Error as e:
                logger.error(f"get_files_with_exif_in_scope error: {e}")
                return []

    def get_cached_geocode(self, lat_key: str, lon_key: str) -> Optional[str]:
        with self.lock:
            try:
                row = self.conn.execute(
                    "SELECT place_name FROM geocode_cache WHERE lat_key = ? AND lon_key = ?",
                    (lat_key, lon_key),
                ).fetchone()
                return row[0] if row is not None else None
            except sqlite3.Error:
                return None

    def save_cached_geocode(
        self, lat_key: str, lon_key: str, place_name: str, raw_display: str = ""
    ) -> None:
        with self.lock:
            try:
                self.conn.execute(
                    """INSERT OR REPLACE INTO geocode_cache
                       (lat_key, lon_key, place_name, raw_display, updated_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (lat_key, lon_key, place_name, raw_display, time.time()),
                )
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"save_cached_geocode error: {e}")

    # ------------------------------------------------------------------
    # 自分で名前を付けた、よく行く場所
    # ------------------------------------------------------------------
    def list_named_places(self) -> List[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT id, name, lat, lon FROM named_places ORDER BY id").fetchall()
        return [{"id": pid, "name": name, "lat": lat, "lon": lon} for pid, name, lat, lon in rows]

    def save_named_place(self, name: str, lat: float, lon: float, place_id: Optional[int] = None) -> int:
        """場所に名前を付ける。place_id を渡すと、その場所の名前を付け直す。"""
        with self.lock:
            if place_id is not None:
                changed = self.conn.execute(
                    "UPDATE named_places SET name = ? WHERE id = ?", (name, place_id)).rowcount
                if changed:
                    self.conn.commit()
                    return place_id
            cursor = self.conn.execute(
                "INSERT INTO named_places (name, lat, lon, created_at) VALUES (?, ?, ?, ?)",
                (name, lat, lon, time.time()))
            self.conn.commit()
            return int(cursor.lastrowid)

    def delete_named_place(self, place_id: int) -> bool:
        with self.lock:
            removed = self.conn.execute("DELETE FROM named_places WHERE id = ?", (place_id,)).rowcount
            self.conn.commit()
            return removed > 0
