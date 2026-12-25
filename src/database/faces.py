"""DatabaseManager の部品: 顔検出の結果（スキャン記録と顔データ）。"""
import logging
import os
import sqlite3
import time
from typing import Dict, List, Optional, Tuple

from src.utils import is_in_ai_folder, path_under_root

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class FacesMixin(DatabaseBase):
    """顔検出の結果（スキャン記録と顔データ）"""

    # ------------------------------------------------------------------
    # Phase 2: 顔検出・人物クラスタリング DB 操作
    # ------------------------------------------------------------------
    def get_face_scan_stats(self, model_name: str, include_videos: bool = False) -> dict:
        """現在のライブラリに対する顔スキャン進捗と検出統計を返す（既定は画像のみ・動画除外）。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT f.id, f.path, f.extension, s.face_count
                       FROM files f
                       LEFT JOIN face_scans s
                         ON f.id = s.file_id AND s.model_name = ?
                       WHERE f.status != 'trash'""",
                    (model_name,),
                ).fetchall()
                total = 0
                scanned = 0
                files_with_faces = 0
                total_faces = 0
                excluded_videos = 0
                for _fid, path, ext, fc in rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                        continue
                    if not include_videos and self._is_video_entry(path, ext):
                        excluded_videos += 1
                        continue
                    total += 1
                    if fc is not None:
                        scanned += 1
                        if fc > 0:
                            files_with_faces += 1
                            total_faces += int(fc)
                people_count = self.conn.execute(
                    "SELECT COUNT(*) FROM people WHERE ignored = 0"
                ).fetchone()[0]
                return {
                    "model_name": model_name,
                    "total": total,
                    "scanned": scanned,
                    "pending": max(0, total - scanned),
                    "files_with_faces": files_with_faces,
                    "total_faces": total_faces,
                    "people_count": int(people_count),
                    "excluded_videos": excluded_videos,
                }
            except sqlite3.Error as e:
                logger.error(f"get_face_scan_stats error: {e}")
                return {
                    "model_name": model_name,
                    "total": 0,
                    "scanned": 0,
                    "pending": 0,
                    "files_with_faces": 0,
                    "total_faces": 0,
                    "people_count": 0,
                    "excluded_videos": 0,
                }

    def get_files_needing_face_scan(
        self,
        model_name: str,
        limit: int = 64,
        after_id: int = 0,
        include_videos: bool = False,
    ) -> List[Tuple[int, str, str]]:
        """顔スキャン未実施のファイル (id, path, extension) を返す（_AI_人物_*・既定は動画も除外）。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT f.id, f.path, f.extension
                       FROM files f
                       LEFT JOIN face_scans s
                         ON f.id = s.file_id AND s.model_name = ?
                       WHERE f.status != 'trash'
                         AND f.id > ?
                         AND s.file_id IS NULL
                       ORDER BY f.id ASC""",
                    (model_name, after_id),
                ).fetchall()
                result: List[Tuple[int, str, str]] = []
                for fid, path, ext in rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                        continue
                    if not include_videos and self._is_video_entry(path, ext):
                        continue
                    result.append((fid, path, ext or ""))
                    if len(result) >= limit:
                        break
                return result
            except sqlite3.Error as e:
                logger.error(f"get_files_needing_face_scan error: {e}")
                return []

    def save_face_scan_batch(
        self,
        model_name: str,
        scan_counts: List[Tuple[int, int]],
        face_rows: List[Tuple[int, float, float, float, float, float, bytes]],
    ) -> None:
        """
        1バッチ分の顔スキャン結果（face_scans + faces）を原子的に保存する。
        scan_counts: [(file_id, face_count), ...]
        face_rows:   [(file_id, bx, by, bw, bh, det_score, embedding_bytes), ...]
        """
        now_ts = time.time()
        with self.lock:
            try:
                if scan_counts:
                    file_ids = [fid for fid, _ in scan_counts]
                    placeholders = ",".join("?" for _ in file_ids)
                    self.conn.execute(
                        f"DELETE FROM faces WHERE model_name = ? AND file_id IN ({placeholders})",
                        [model_name, *file_ids],
                    )
                    self.conn.executemany(
                        """INSERT OR REPLACE INTO face_scans
                           (file_id, model_name, face_count, scanned_at)
                           VALUES (?, ?, ?, ?)""",
                        [(fid, model_name, cnt, now_ts) for fid, cnt in scan_counts],
                    )
                if face_rows:
                    self.conn.executemany(
                        """INSERT INTO faces
                           (file_id, model_name, bbox_x, bbox_y, bbox_w, bbox_h, det_score, embedding, person_id)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)""",
                        [
                            (fid, model_name, bx, by, bw, bh, score, emb)
                            for fid, bx, by, bw, bh, score, emb in face_rows
                        ],
                    )
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"save_face_scan_batch error: {e}")
                raise

    def load_all_faces(self, model_name: str, include_foldered: bool = False) -> List[Tuple[int, int, str, str, float, float, float, float, float, bytes, Optional[int], Optional[bytes], int]]:
        """現在のライブラリの全検出顔を返す（人物フォルダへ移した写真の顔は、include_foldered のときだけ）。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT fc.id, fc.file_id, f.path, f.filename,
                              fc.bbox_x, fc.bbox_y, fc.bbox_w, fc.bbox_h,
                              fc.det_score, fc.embedding, fc.person_id, fc.embedding_hq,
                              fc.auto_joined
                       FROM faces fc
                       INNER JOIN files f ON f.id = fc.file_id
                       WHERE fc.model_name = ?
                         AND f.status != 'trash'
                       ORDER BY fc.id ASC""",
                    (model_name,),
                ).fetchall()
                result = []
                for row in rows:
                    path = row[2]
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if not include_foldered and is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                        continue
                    result.append(row)
                return result
            except sqlite3.Error as e:
                logger.error(f"load_all_faces error: {e}")
                return []

    # ------------------------------------------------------------------
    # 高精度モード（2 つ目の顔 AI の特徴）
    # ------------------------------------------------------------------
    def is_face_hq_enabled(self) -> bool:
        return self.get_setting("face_high_quality") == "1"

    def set_face_hq_enabled(self, enabled: bool) -> None:
        self.set_setting("face_high_quality", "1" if enabled else "0")

    def get_files_needing_face_hq(
        self, model_name: str
    ) -> List[Tuple[str, str, Dict[int, Tuple[float, float, float, float]]]]:
        """まだ高精度の特徴が無い顔のある写真を (パス, 拡張子, {顔の番号: 四角}) で返す。"""
        files: Dict[int, Tuple[str, str, Dict[int, Tuple[float, float, float, float]]]] = {}
        for row in self.load_all_faces(model_name, include_foldered=True):
            if row[11] is None:
                path = row[2]
                entry = files.setdefault(row[1], (path, os.path.splitext(path)[1].lower(), {}))
                entry[2][row[0]] = (row[4], row[5], row[6], row[7])
        return list(files.values())

    def count_files_needing_face_hq(self, model_name: str) -> int:
        """画面が数秒ごとに聞くので、特徴の中身は読まずに数える。"""
        root_path = self.get_setting("root_path")
        with self.lock:
            rows = self.conn.execute(
                """SELECT DISTINCT f.id, f.path FROM faces fc INNER JOIN files f ON f.id = fc.file_id
                   WHERE fc.embedding_hq IS NULL AND fc.model_name = ? AND f.status != 'trash'""",
                (model_name,)).fetchall()
        return sum(1 for _fid, path in rows if not root_path or path_under_root(path, root_path))

    def save_face_hq(self, rows: List[Tuple[int, bytes]]) -> None:
        with self.lock:
            self.conn.executemany(
                "UPDATE faces SET embedding_hq = ? WHERE id = ?", [(data, face_id) for face_id, data in rows])
            self.conn.commit()

    def get_face_by_id(self, face_id: int) -> Optional[dict]:
        with self.lock:
            try:
                row = self.conn.execute(
                    """SELECT fc.id, fc.file_id, f.path, f.filename, f.extension,
                              fc.bbox_x, fc.bbox_y, fc.bbox_w, fc.bbox_h,
                              fc.det_score, fc.person_id
                       FROM faces fc
                       INNER JOIN files f ON f.id = fc.file_id
                       WHERE fc.id = ?""",
                    (face_id,),
                ).fetchone()
                if not row:
                    return None
                return {
                    "id": row[0],
                    "file_id": row[1],
                    "path": row[2],
                    "filename": row[3],
                    "extension": row[4],
                    "bbox_x": row[5],
                    "bbox_y": row[6],
                    "bbox_w": row[7],
                    "bbox_h": row[8],
                    "det_score": row[9],
                    "person_id": row[10],
                }
            except sqlite3.Error as e:
                logger.error(f"get_face_by_id error: {e}")
                return None
