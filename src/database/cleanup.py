"""DatabaseManager の部品: 解析結果の保存と、重複・ピンボケ・極小・類似の候補。"""
import logging
import os
import sqlite3
import time
from typing import Dict, List, Optional, Tuple

from src.config import config
from src.utils import path_under_root

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class CleanupMixin(DatabaseBase):
    """解析結果の保存と、重複・ピンボケ・極小・類似の候補"""

    def update_analysis_result(self, fid: int, md5: Optional[str], phash: Optional[str],
                               blur: float, status: str = 'analyzed') -> None:
        """解析結果を保存する。仕分け済み（sorted）の目印は、未分類の絞り込みに使うので上書きしない。"""
        with self.lock:
            try:
                self.conn.execute(
                    "UPDATE files SET hash_value=?, p_hash=?, blur_score=?, analyzed_at=?, "
                    "status = CASE WHEN status = 'sorted' THEN status ELSE ? END WHERE id=?",
                    (md5, phash, blur, time.time(), status, fid))
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Failed to update analysis result for file_id {fid}: {e}")
                raise

    def get_duplicate_groups(self, use_full_hash: bool = False) -> List[Tuple[str, int, List[int]]]:
        """
        重複グループを (hash, size, [file_id, ...]) のリストで取得する。

        簡易ハッシュ (hash_value) は先頭 8KB の MD5 でしかないため、
        同一ヘッダを持つ別ファイル（同一機種の動画・RAW など）が
        簡単に衝突する。ハッシュ単独ではなく **(ハッシュ, ファイルサイズ)**
        をキーにすることで、この誤検出を大幅に減らす。

        グループ化は現在の root_path 配下のファイルのみを対象にする
        （ライブラリ横断で数えると UI の件数と実体がずれるため）。
        """
        col = 'full_hash' if use_full_hash else 'hash_value'
        root_path = self.get_setting("root_path")
        with self.lock:
            rows = self.conn.execute(
                f"SELECT id, path, {col}, size FROM files "
                f"WHERE {col} IS NOT NULL AND {col} != '' AND status != 'trash' "
                f"ORDER BY id").fetchall()

        links = self._link_dest_keys()
        buckets: Dict[Tuple[str, int], List[int]] = {}
        for fid, path, hash_val, size in rows:
            if root_path and not path_under_root(path, root_path):
                continue
            if links and os.path.normcase(os.path.normpath(path)) in links:
                continue
            buckets.setdefault((hash_val, int(size or 0)), []).append(fid)

        groups = [(h, size, ids) for (h, size), ids in buckets.items() if len(ids) > 1]
        groups.sort(key=lambda g: len(g[2]), reverse=True)
        return groups

    def get_duplicate_hashes(self, use_full_hash: bool = False) -> List[Tuple[str, int, int]]:
        """重複グループの (hash, size, 件数) 一覧。use_full_hash=True で完全ハッシュ比較"""
        return [(h, size, len(ids)) for h, size, ids in self.get_duplicate_groups(use_full_hash)]

    def get_files_by_hash(self, val, use_full_hash: bool = False, size: Optional[int] = None):
        """指定ハッシュ値に一致するファイル一覧を取得（現在の root_path 配下のみ）

        size を渡した場合はファイルサイズも一致するものだけに絞り込む。
        """
        col = 'full_hash' if use_full_hash else 'hash_value'
        root_path = self.get_setting("root_path")
        with self.lock:
            rows = self.conn.execute(
                f"SELECT id, path, size, mtime FROM files WHERE {col} = ? AND status != 'trash'", (val,)).fetchall()
        if size is not None:
            rows = [r for r in rows if int(r[2] or 0) == int(size)]
        if root_path:
            rows = [r for r in rows if path_under_root(r[1], root_path)]
        return rows

    def update_full_hash(self, fid: int, full_hash: str) -> None:
        """完全ハッシュ値を個別に更新"""
        with self.lock:
            try:
                self.conn.execute('UPDATE files SET full_hash=? WHERE id=?', (full_hash, fid))
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Failed to update full_hash for file_id {fid}: {e}")

    def get_files_needing_full_hash(self, limit: int = 500,
                                    quick_groups: Optional[List[Tuple[str, int, List[int]]]] = None
                                    ) -> List[Tuple[int, str, int]]:
        """完全ハッシュが未計算かつ簡易重複候補のファイル一覧を取得

        候補判定は (簡易ハッシュ, サイズ) が一致するグループに限定する。
        ハッシュだけで候補にすると、先頭 8KB が同じだけの無関係なファイルまで
        全体 MD5 の対象になり、無駄な I/O が発生する。

        quick_groups を渡すと簡易ハッシュのグループ化をやり直さない。
        """
        if quick_groups is None:
            quick_groups = self.get_duplicate_groups(use_full_hash=False)
        candidate_ids = [fid for _h, _size, ids in quick_groups for fid in ids]
        if not candidate_ids:
            return []
        # SQLite のバインド変数上限を避けるためチャンク分割して問い合わせる
        chunk_size = 500
        rows: List[Tuple[int, str, int]] = []
        with self.lock:
            for start in range(0, len(candidate_ids), chunk_size):
                chunk = candidate_ids[start:start + chunk_size]
                placeholders = ','.join('?' for _ in chunk)
                rows.extend(self.conn.execute(
                    f"SELECT id, path, size FROM files "
                    f"WHERE full_hash IS NULL AND id IN ({placeholders})", chunk).fetchall())
        rows.sort(key=lambda r: int(r[2] or 0))
        return rows[:limit]

    def count_files_needing_full_hash(self,
                                      quick_groups: Optional[List[Tuple[str, int, List[int]]]] = None) -> int:
        """完全ハッシュ未計算の重複候補ファイル数"""
        return len(self.get_files_needing_full_hash(limit=1_000_000, quick_groups=quick_groups))

    def clear_full_hashes(self) -> None:
        """全ファイルの full_hash をクリア"""
        with self.lock:
            try:
                self.conn.execute("UPDATE files SET full_hash = NULL")
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Failed to clear full hashes: {e}")

    def get_blurry_files(self, th, limit: Optional[int] = None):
        """ぼけ候補を (id, path) で返す。既定は config.BLUR_LIST_LIMIT 件で打ち切る。"""
        return self._blurry_files_all(th)[:int(limit if limit is not None else config.BLUR_LIST_LIMIT)]

    def count_blurry_files(self, th) -> int:
        """打ち切り前のぼけ候補の総数（UI に「上限で省略された」旨を出すため）"""
        return len(self._blurry_files_all(th))

    def _blurry_files_all(self, th):
        # 動画ファイルを除外（blur_score=0 のまま登録されるため）
        video_exts = tuple(config.VIDEO_EXTENSIONS)
        placeholders = ','.join('?' for _ in video_exts)
        root_path = self.get_setting("root_path")
        with self.lock:
            rows = self.conn.execute(
                f'SELECT id, path, blur_score FROM files '
                f'WHERE blur_score > 0 AND blur_score < ? AND status != "trash" '
                f'AND extension NOT IN ({placeholders}) '
                f'ORDER BY blur_score ASC',
                (th, *video_exts)).fetchall()
            items = [(r[0], r[1]) for r in rows]
        if root_path:
            items = [it for it in items if path_under_root(it[1], root_path)]
        return items

    def get_small_files(self, max_size: int, limit: int = 5000):
        """指定サイズ未満（バイト）のゴミ箱以外ファイルを (id, path, size) で返す（root_path 配下のみ）。"""
        return self._small_files_all(max_size)[:int(limit)]

    def count_small_files(self, max_size: int) -> int:
        """打ち切り前の低容量ファイル総数"""
        return len(self._small_files_all(max_size))

    def _small_files_all(self, max_size: int):
        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT id, path, size FROM files "
                    "WHERE size < ? AND status != 'trash' "
                    "ORDER BY size ASC",
                    (int(max_size),)).fetchall()
                items = [(r[0], r[1], r[2]) for r in rows]
            except sqlite3.Error as e:
                logger.error(f"get_small_files error: {e}")
                return []
        if root_path:
            items = [it for it in items if path_under_root(it[1], root_path)]
        return items

    def get_similarity_rows(self, model_name: str):
        """
        類似写真を探すための (id, phash, 撮影時刻, AI ベクトル) を ID 順に返す。

        撮影時刻は、写真の記録かファイル名から分かるものだけ（保存日時は連写の判断に使えない）。
        分からない項目は None。
        """
        targets = {row[0] for row in self.get_files_with_phash()}
        with self.lock:
            rows = self.conn.execute(
                "SELECT f.id, f.p_hash, CASE WHEN x.taken_source != 'mtime' THEN x.taken_at END, "
                "       CASE WHEN e.dim > 0 THEN e.vector END "
                "FROM files f "
                "LEFT JOIN file_exif x ON x.file_id = f.id "
                "LEFT JOIN file_embeddings e ON e.file_id = f.id AND e.model_name = ? "
                "WHERE f.p_hash IS NOT NULL AND f.p_hash != '' ORDER BY f.id", (model_name,)).fetchall()
        return [row for row in rows if row[0] in targets]

    def get_files_with_phash(self):
        """p_hash を持つファイルを返す。空文字（解析スキップ分）は候補にしない。"""
        root_path = self.get_setting("root_path")
        with self.lock:
            rows = self.conn.execute(
                "SELECT id, path, p_hash, mtime, size FROM files "
                "WHERE p_hash IS NOT NULL AND p_hash != '' AND status != 'trash'").fetchall()
        if root_path:
            rows = [r for r in rows if path_under_root(r[1], root_path)]
        links = self._link_dest_keys()
        if links:
            rows = [r for r in rows if os.path.normcase(os.path.normpath(r[1])) not in links]
        return rows
