import sqlite3
import logging
import math
import os
import shutil
import time
from threading import RLock
from datetime import datetime
from typing import Dict, Optional, List, Tuple, Set, Any

from src.config import config
from src.utils import is_in_ai_folder, path_under_root

logger = logging.getLogger(__name__)


class DatabaseManager:
    """
    データベース管理クラス
    SQLiteデータベースを使用して画像ファイルのメタデータとサムネイルを管理します。
    スレッドセーフな実装です。
    """

    def __init__(self, db_path: str = None):
        self.db_path = db_path or config.DB_NAME
        self.lock = RLock()
        self.conn: Optional[sqlite3.Connection] = None
        self._connect()
        self.init_db()

    def _connect(self) -> None:
        try:
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            if config.DB_WAL_MODE:
                self.conn.execute("PRAGMA journal_mode=WAL")
            # パフォーマンス最適化
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute("PRAGMA cache_size=-16000")   # 16MB キャッシュ
            self.conn.execute("PRAGMA temp_store=MEMORY")
        except sqlite3.Error as e:
            logger.error(f"Failed to connect to database {self.db_path}: {e}")
            raise

    def init_db(self) -> None:
        with self.lock:
            try:
                c = self.conn.cursor()
                c.execute('''CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT UNIQUE, filename TEXT, extension TEXT,
                    size INTEGER, mtime TIMESTAMP, status TEXT DEFAULT 'unprocessed',
                    hash_value TEXT, p_hash TEXT, blur_score REAL)''')
                c.execute('''CREATE TABLE IF NOT EXISTS thumbnails (
                    file_id INTEGER PRIMARY KEY, data BLOB, FOREIGN KEY(file_id) REFERENCES files(id))''')
                c.execute('''CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY, value TEXT)''')
                c.execute('''CREATE TABLE IF NOT EXISTS custom_categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category_name TEXT NOT NULL,
                    usage_count INTEGER DEFAULT 1,
                    last_used TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
                c.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_custom_category_name ON custom_categories (category_name)')
                logger.info("Database: custom_categories table initialized")
                c.execute('CREATE INDEX IF NOT EXISTS idx_path ON files (path)')
                c.execute('CREATE INDEX IF NOT EXISTS idx_status ON files (status)')
                c.execute('CREATE INDEX IF NOT EXISTS idx_hash ON files (hash_value)')
                c.execute('CREATE INDEX IF NOT EXISTS idx_mtime ON files (mtime)')
                # マイグレーション: full_hash カラムを追加（既存 DB 対応）
                self._migrate_add_column(c, 'files', 'full_hash', 'TEXT')
                c.execute('CREATE INDEX IF NOT EXISTS idx_full_hash ON files (full_hash)')
                # ゴミ箱に移した時刻（Unix 秒）。退避期間経過前の完全削除を防ぐ
                self._migrate_add_column(c, 'files', 'trashed_at', 'REAL')
                # トリアージ結果（keep/discard/skip）。未トリアージは NULL
                self._migrate_add_column(c, 'files', 'triage_status', 'TEXT')
                c.execute('CREATE INDEX IF NOT EXISTS idx_triage_status ON files (triage_status)')
                # カスタムカテゴリの CLIP 用プロンプト（任意）
                self._migrate_add_column(c, 'custom_categories', 'prompt', 'TEXT')
                # AI 画像特徴ベクトル（CLIP 等の L2 正規化済み float32 埋め込み）
                c.execute('''CREATE TABLE IF NOT EXISTS file_embeddings (
                    file_id INTEGER PRIMARY KEY,
                    model_name TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    vector BLOB NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE)''')
                c.execute('CREATE INDEX IF NOT EXISTS idx_file_embeddings_model ON file_embeddings (model_name)')
                # カテゴリー仕分け移動の履歴（バッチ単位で Undo できるように記録）
                c.execute('''CREATE TABLE IF NOT EXISTS move_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT NOT NULL,
                    file_id INTEGER NOT NULL,
                    src_path TEXT NOT NULL,
                    dest_path TEXT NOT NULL,
                    category_name TEXT,
                    created_at REAL NOT NULL)''')
                c.execute('CREATE INDEX IF NOT EXISTS idx_move_history_batch ON move_history (batch_id)')
                # Phase 2: 顔検出スキャン済み記録（顔0件の画像も記録して再走査を防ぐ）
                c.execute('''CREATE TABLE IF NOT EXISTS face_scans (
                    file_id INTEGER PRIMARY KEY,
                    model_name TEXT NOT NULL,
                    face_count INTEGER NOT NULL DEFAULT 0,
                    scanned_at REAL NOT NULL,
                    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE)''')
                c.execute('CREATE INDEX IF NOT EXISTS idx_face_scans_model ON face_scans (model_name)')
                # Phase 2: 人物マスタ（クラスタリング自動生成 + ユーザー命名・統合・除外）
                c.execute('''CREATE TABLE IF NOT EXISTS people (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    is_named INTEGER NOT NULL DEFAULT 0,
                    ignored INTEGER NOT NULL DEFAULT 0,
                    representative_face_id INTEGER,
                    created_at REAL NOT NULL)''')
                # Phase 2: 検出された顔（正規化 bbox 0..1 + 128次元 SFace L2正規化ベクトル）
                c.execute('''CREATE TABLE IF NOT EXISTS faces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_id INTEGER NOT NULL,
                    model_name TEXT NOT NULL,
                    bbox_x REAL NOT NULL,
                    bbox_y REAL NOT NULL,
                    bbox_w REAL NOT NULL,
                    bbox_h REAL NOT NULL,
                    det_score REAL NOT NULL,
                    embedding BLOB NOT NULL,
                    person_id INTEGER,
                    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE,
                    FOREIGN KEY(person_id) REFERENCES people(id) ON DELETE SET NULL)''')
                c.execute('CREATE INDEX IF NOT EXISTS idx_faces_file ON faces (file_id)')
                c.execute('CREATE INDEX IF NOT EXISTS idx_faces_person ON faces (person_id)')
                c.execute('CREATE INDEX IF NOT EXISTS idx_faces_model ON faces (model_name)')
                # Phase 3: EXIF 撮影日時・GPS メタデータキャッシュ（クロス分類用）
                c.execute('''CREATE TABLE IF NOT EXISTS file_exif (
                    file_id INTEGER PRIMARY KEY,
                    taken_at REAL,
                    taken_source TEXT NOT NULL DEFAULT 'mtime',
                    lat REAL,
                    lon REAL,
                    scanned_at REAL NOT NULL,
                    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE)''')
                c.execute('CREATE INDEX IF NOT EXISTS idx_file_exif_taken ON file_exif (taken_at)')
                # Phase 3: 逆ジオコーディング（GPS → 地名・施設名）の永続キャッシュ
                c.execute('''CREATE TABLE IF NOT EXISTS geocode_cache (
                    lat_key TEXT NOT NULL,
                    lon_key TEXT NOT NULL,
                    place_name TEXT,
                    raw_display TEXT,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (lat_key, lon_key))''')
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Failed to initialize database: {e}")
                raise

    @staticmethod
    def _migrate_add_column(cursor, table: str, column: str, col_type: str) -> None:
        """既存テーブルにカラムが存在しなければ追加する"""
        try:
            cols = [row[1] for row in cursor.execute(f"PRAGMA table_info({table})").fetchall()]
            if column not in cols:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
                logger.info(f"Migration: added column '{column}' to '{table}'")
        except sqlite3.Error as e:
            logger.warning(f"Migration failed for {table}.{column}: {e}")

    def rebuild_db(self) -> None:
        with self.lock:
            try:
                if self.conn:
                    try:
                        self.conn.close()
                    except sqlite3.Error as e:
                        logger.warning(f"Error closing connection: {e}")
                db_files = [self.db_path, f"{self.db_path}-wal", f"{self.db_path}-shm"]
                for db_file in db_files:
                    if os.path.exists(db_file):
                        try:
                            os.remove(db_file)
                        except (OSError, IOError) as e:
                            logger.error(f"Failed to remove database file {db_file}: {e}")
                            raise
                self._connect()
                self.init_db()
                logger.info("Database rebuilt successfully")
            except Exception as e:
                logger.error(f"DB Rebuild Error: {e}", exc_info=True)
                try:
                    self._connect()
                except Exception as reconnect_error:
                    logger.error(f"Failed to reconnect after rebuild error: {reconnect_error}")
                    raise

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

    def insert_file(self, path: str, size: int, mtime: float) -> bool:
        if not config.validate_path(path):
            logger.warning(f"Invalid path for insert_file: {path}")
            return False
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].lower()
        try:
            with self.lock:
                c = self.conn.cursor()
                c.execute('INSERT OR IGNORE INTO files (path, filename, extension, size, mtime) VALUES (?, ?, ?, ?, ?)',
                          (path, name, ext, size, mtime))
                self.conn.commit()
                return c.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"Failed to insert file {path}: {e}")
            return False

    def remove_files(self, paths: Set[str]) -> None:
        if not paths:
            return
        valid_paths = [p for p in paths if config.validate_path(p)]
        if len(valid_paths) != len(paths):
            logger.warning(f"Some paths were invalid and skipped: {len(paths) - len(valid_paths)} paths")
        with self.lock:
            try:
                c = self.conn.cursor()
                paths_list = list(valid_paths)
                for i in range(0, len(paths_list), config.BATCH_SIZE_DELETE):
                    chunk = paths_list[i:i + config.BATCH_SIZE_DELETE]
                    placeholders = ','.join('?' for _ in chunk)
                    c.execute(
                        f"DELETE FROM thumbnails WHERE file_id IN (SELECT id FROM files WHERE path IN ({placeholders}))",
                        chunk)
                    c.execute(f"DELETE FROM files WHERE path IN ({placeholders})", chunk)
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Failed to remove files: {e}")
                raise

    def prune_missing_file_paths(self, include_trash: bool = True) -> int:
        """
        DB に登録されたパスについて、ディスク上に実在しない行を削除する（全件チェック）。
        エクスプローラ等でファイルを移動・削除したあとのゴースト行を除去する。

        Args:
            include_trash: True のとき status='trash' の行も対象（実体が消えたゴミ箱行を除去）

        Returns:
            削除した行の件数。

        Note:
            NAS 等が一時的にオフラインのとき、存在しないと誤判定され行が消える可能性がある。
        """
        with self.lock:
            if include_trash:
                rows = self.conn.execute("SELECT id, path FROM files").fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT id, path FROM files WHERE status != 'trash'"
                ).fetchall()

        missing_paths: Set[str] = set()
        invalid_ids: List[int] = []
        # 親ディレクトリの存在チェック結果のキャッシュ（同一フォルダの連続判定を高速化）
        parent_alive: dict = {}
        skipped_offline = 0

        for i, (fid, path) in enumerate(rows):
            if not path or not str(path).strip():
                invalid_ids.append(fid)
                continue
            if not config.validate_path(path):
                invalid_ids.append(fid)
                continue
            norm = os.path.normpath(path)
            try:
                if not os.path.exists(norm):
                    # 親フォルダごと見えない場合は「ファイルが消された」のではなく
                    # OneDrive/NAS/外付けドライブが一時的にオフラインの可能性が高い。
                    # 誤ってライブラリ記録を全消ししないよう、この行は温存する。
                    parent = os.path.dirname(norm)
                    if parent not in parent_alive:
                        try:
                            parent_alive[parent] = os.path.isdir(parent)
                        except OSError:
                            parent_alive[parent] = False
                    if not parent_alive[parent]:
                        skipped_offline += 1
                        continue
                    missing_paths.add(path)
            except OSError as e:
                logger.warning(f"prune_missing_file_paths: exists check failed for {path}: {e}")

            if config.LOW_LOAD_MODE and (i + 1) % 1000 == 0:
                time.sleep(config.LOW_LOAD_SLEEP_TIME)

        removed = 0
        for fid in invalid_ids:
            if self.delete_file_record(fid):
                removed += 1

        if missing_paths:
            self.remove_files(missing_paths)
            removed += len(missing_paths)

        if skipped_offline:
            logger.warning(
                f"prune_missing_file_paths: kept {skipped_offline} row(s) whose parent folder is "
                f"unreachable (offline drive?) instead of deleting them"
            )
        if removed:
            logger.info(f"prune_missing_file_paths: removed {removed} stale row(s)")
        return removed

    def get_file_count(self) -> int:
        with self.lock:
            try:
                return self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            except sqlite3.Error as e:
                logger.error(f"Failed to get file count: {e}")
                return 0

    def get_unprocessed_count(self) -> int:
        """未解析件数（現在の root_path 配下のみ）。"""
        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT path FROM files WHERE status = 'unprocessed'").fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get unprocessed count: {e}")
                return 0
        if not root_path:
            return len(rows)
        return sum(1 for (path,) in rows if path_under_root(path, root_path))

    def get_unprocessed_files(self, limit: int = 1000) -> List[Tuple[int, str, str, int]]:
        """未解析ファイル一覧（現在の root_path 配下のみ）。

        SQL の LIMIT ではなく Python 側で絞り込んでから件数を切る。
        LIMIT 後に絞り込むと、範囲外のファイルだけがヒットしたバッチで
        空リストが返り、範囲内の未解析ファイルが取り残されるため。
        """
        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT id, path, extension, size FROM files WHERE status = 'unprocessed'").fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get unprocessed files: {e}")
                return []
        if root_path:
            rows = [r for r in rows if path_under_root(r[1], root_path)]
        return rows[:limit]

    def get_root_scope_stats(self, root_path: str) -> dict:
        """指定ルート配下（ゴミ箱を除く）の登録件数・解析状況を集計する。"""
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT path, status FROM files WHERE status != 'trash'").fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get root scope stats for {root_path}: {e}")
                return {"total": 0, "analyzed": 0, "unprocessed": 0}
        total = 0
        unprocessed = 0
        for path, status in rows:
            if not path_under_root(path, root_path):
                continue
            total += 1
            if status == "unprocessed":
                unprocessed += 1
        return {"total": total, "analyzed": total - unprocessed, "unprocessed": unprocessed}

    def reset_analysis_under_root(self, root_path: str) -> int:
        """指定ルート配下（ゴミ箱を除く）のファイルを未解析状態に戻す。再解析のテスト/やり直し用。"""
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT id, path FROM files WHERE status != 'trash'").fetchall()
                ids = [fid for fid, path in rows if path_under_root(path, root_path)]
                if not ids:
                    return 0
                placeholders = ",".join("?" for _ in ids)
                self.conn.execute(
                    f"UPDATE files SET status='unprocessed', hash_value=NULL, p_hash=NULL, "
                    f"blur_score=NULL WHERE id IN ({placeholders})", ids)
                self.conn.commit()
                return len(ids)
            except sqlite3.Error as e:
                logger.error(f"Failed to reset analysis under root {root_path}: {e}")
                raise

    def clear_scan_records(self, root_path: Optional[str] = None) -> dict:
        """
        スキャンで取り込んだファイル記録（とサムネイル）を削除する。

        **ディスク上のファイルには一切触れない。** 消えるのは DB 上の記録だけで、
        次に Scan すれば同じものが再度取り込まれる。

        ゴミ箱(status='trash')の行は対象外にする。これらは既にゴミ箱フォルダへ
        物理移動済みで、記録を消すと元の場所へ戻せなくなるため。
        （ゴミ箱を空にするのは Trash 画面の役割）

        Args:
            root_path: 対象ライブラリ。None ならすべての読み込み記録が対象。

        Returns:
            {"deleted": 削除した件数, "kept_trash": 残したゴミ箱の件数}
        """
        with self.lock:
            try:
                rows = self.conn.execute("SELECT id, path, status FROM files").fetchall()

                target_ids = []
                kept_trash = 0
                for fid, path, status in rows:
                    if status == "trash":
                        kept_trash += 1
                        continue
                    if root_path and not path_under_root(path, root_path):
                        continue
                    target_ids.append(fid)

                # SQLite の変数上限を避けるため分割して削除する
                for start in range(0, len(target_ids), config.BATCH_SIZE_DELETE):
                    chunk = target_ids[start:start + config.BATCH_SIZE_DELETE]
                    placeholders = ",".join("?" for _ in chunk)
                    self.conn.execute(
                        f"DELETE FROM thumbnails WHERE file_id IN ({placeholders})", chunk)
                    self.conn.execute(
                        f"DELETE FROM files WHERE id IN ({placeholders})", chunk)

                self.conn.commit()
                logger.info(
                    "Cleared %d scan records (root=%s, kept %d trash rows)",
                    len(target_ids), root_path or "ALL", kept_trash,
                )
                return {"deleted": len(target_ids), "kept_trash": kept_trash}
            except sqlite3.Error as e:
                self.conn.rollback()
                logger.error(f"Failed to clear scan records (root={root_path}): {e}")
                raise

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
         blur_score, full_hash, trashed_at, triage_status) = row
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
            "is_best_in_group": False,
            "scan_phase": None,
        }

    _FILE_COLUMNS = (
        "id, path, filename, extension, size, mtime, status, hash_value, p_hash, "
        "blur_score, full_hash, trashed_at, triage_status"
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
                    "SELECT path, status, triage_status FROM files").fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get library stats: {e}")
                return {"total": 0, "analyzed": 0, "unprocessed": 0, "triaged": 0, "trashed": 0,
                        "root_path": root_path}
        total = analyzed = unprocessed = triaged = trashed = 0
        for path, status, triage_status in rows:
            # ゴミ箱はライブラリ横断で 1 つ（root_path の外にある）ため、
            # root で絞らずに全件数える。Trash ページの表示件数と一致させる。
            if status == "trash":
                trashed += 1
                continue
            if root_path and not path_under_root(path, root_path):
                continue
            # total は現在のライブラリの「ゴミ箱以外」の件数（total == analyzed + unprocessed）
            total += 1
            if status == "unprocessed":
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

    def update_analysis_result(self, fid: int, md5: Optional[str], phash: Optional[str],
                               blur: float, status: str = 'analyzed') -> None:
        with self.lock:
            try:
                self.conn.execute('UPDATE files SET hash_value=?, p_hash=?, blur_score=?, status=? WHERE id=?',
                                  (md5, phash, blur, status, fid))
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

        buckets: Dict[Tuple[str, int], List[int]] = {}
        for fid, path, hash_val, size in rows:
            if root_path and not path_under_root(path, root_path):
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

    def get_files_with_phash(self):
        """p_hash を持つファイルを返す。空文字（解析スキップ分）は候補にしない。"""
        root_path = self.get_setting("root_path")
        with self.lock:
            rows = self.conn.execute(
                "SELECT id, path, p_hash, mtime, size FROM files "
                "WHERE p_hash IS NOT NULL AND p_hash != '' AND status != 'trash'").fetchall()
        if root_path:
            rows = [r for r in rows if path_under_root(r[1], root_path)]
        return rows

    def get_all_files(self):
        with self.lock:
            return [r[0] for r in
                    self.conn.execute("SELECT path FROM files WHERE status != 'trash' ORDER BY mtime DESC").fetchall()]

    def get_all_files_with_info(self, scoped_to_root: bool = True):
        """
        (id, path, timestamp) の一覧を撮影時刻順で返す。

        既定では現在の root_path 配下のみ。スマート整理は実ファイルを移動するため、
        過去に別フォルダをスキャンした行を巻き込むと他ライブラリのファイルまで動いてしまう。
        """
        root_path = self.get_setting("root_path") if scoped_to_root else None
        with self.lock:
            rows = self.conn.execute("SELECT id, path, mtime FROM files WHERE status != 'trash' ORDER BY mtime ASC").fetchall()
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

    def connect(self):
        try:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            logger.debug(f"Created new database connection: {self.db_path}")
            return conn
        except sqlite3.Error as e:
            logger.error(f"Failed to connect to database: {e}", exc_info=True)
            return None
        except Exception as e:
            logger.error(f"Unexpected error creating database connection: {e}", exc_info=True)
            return None

    def move_file_to_folder(self, fid: int, src: str, folder: str) -> bool:
        if not config.validate_path(src) or not config.validate_path(folder):
            logger.warning(f"Invalid path for move_file_to_folder: src={src}, folder={folder}")
            return False
        try:
            name = os.path.basename(src)
            dest = os.path.join(folder, name)
            if os.path.abspath(os.path.dirname(src)) == os.path.abspath(folder):
                return True
            if os.path.exists(dest):
                base, ext = os.path.splitext(name)
                dest = os.path.join(folder, f"{base}_{int(time.time())}{ext}")
            shutil.move(src, dest)
            with self.lock:
                try:
                    self.conn.execute(
                        "UPDATE files SET path = ?, status = 'sorted', trashed_at = NULL WHERE id = ?",
                        (dest, fid),
                    )
                    self.conn.commit()
                except sqlite3.Error as db_error:
                    logger.error(f"Failed to update DB after file move: {db_error}")
                    return False
            return True
        except (OSError, IOError, shutil.Error) as e:
            logger.error(f"Failed to move file {src} to {folder}: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error moving file {src} to {folder}: {e}", exc_info=True)
            return False

    def move_to_trash(self, fid: int) -> bool:
        with self.lock:
            try:
                row = self.conn.execute("SELECT path FROM files WHERE id = ?", (fid,)).fetchone()
                if not row:
                    logger.warning(f"File not found in database: id={fid}")
                    return False
                src_path = row[0]
                if not config.validate_path(src_path):
                    logger.warning(f"Invalid path for move_to_trash: {src_path}")
                    return False
                if not os.path.exists(src_path):
                    now_ts = time.time()
                    self.conn.execute(
                        "UPDATE files SET status = 'trash', trashed_at = ? WHERE id = ?",
                        (now_ts, fid),
                    )
                    self.conn.commit()
                    logger.info(f"File already missing, marked as trash: id={fid}")
                    return True
                trash_dir = self.get_trash_folder()
                if not trash_dir:
                    root_path = self.get_setting("root_path")
                    if not root_path or not os.path.exists(root_path):
                        root_path = os.getcwd()
                    if config.validate_path(root_path):
                        trash_dir = os.path.join(root_path, config.TRASH_FOLDER_NAME)
                    else:
                        return False
                try:
                    os.makedirs(trash_dir, exist_ok=True)
                except (OSError, IOError) as e:
                    logger.error(f"Failed to create trash directory {trash_dir}: {e}")
                    return False
                fname = os.path.basename(src_path)
                dest_path = os.path.join(trash_dir, fname)
                if os.path.exists(dest_path):
                    base, ext = os.path.splitext(fname)
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    dest_path = os.path.join(trash_dir, f"{base}_{timestamp}{ext}")
                try:
                    shutil.move(src_path, dest_path)
                    logger.info(f"Moved to Trash: {src_path} -> {dest_path}")
                    now_ts = time.time()
                    self.conn.execute(
                        "UPDATE files SET path = ?, status = 'trash', trashed_at = ? WHERE id = ?",
                        (dest_path, now_ts, fid),
                    )
                    self.conn.commit()
                    return True
                except (OSError, IOError, shutil.Error) as e:
                    logger.error(f"Failed to move file to trash {src_path}: {e}")
                    return False
            except sqlite3.Error as e:
                logger.error(f"Database error in move_to_trash for file_id {fid}: {e}")
                return False
            except Exception as e:
                logger.error(f"Unexpected error in move_to_trash for file_id {fid}: {e}", exc_info=True)
                return False

    def get_trash_files(self) -> List[Tuple[int, str, float, str, Optional[float]]]:
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT id, path, mtime, filename, trashed_at FROM files "
                    "WHERE status = 'trash' ORDER BY mtime DESC"
                ).fetchall()
                return [
                    (r[0], r[1], r[2] or 0, r[3] or os.path.basename(r[1]), r[4])
                    for r in rows
                ]
            except sqlite3.Error as e:
                logger.error(f"Failed to get trash files: {e}")
                return []

    def is_permanent_delete_allowed(self, fid: int) -> bool:
        """ゴミ箱行について、退避期間を経過して完全削除してよいか。"""
        if not config.ENFORCE_TRASH_RETENTION_BEFORE_PERMANENT_DELETE:
            return True
        with self.lock:
            row = self.conn.execute(
                "SELECT status, trashed_at FROM files WHERE id = ?", (fid,)
            ).fetchone()
        if not row or row[0] != "trash":
            return False
        trashed_at = row[1]
        if trashed_at is None:
            return True
        elapsed = time.time() - float(trashed_at)
        need = float(config.TRASH_RETENTION_DAYS) * 86400.0
        return elapsed >= need

    def permanent_delete_blocked_reason(self, fid: int) -> Optional[str]:
        """完全削除がブロックされているとき日本語メッセージ、可能なら None。"""
        if not config.ENFORCE_TRASH_RETENTION_BEFORE_PERMANENT_DELETE:
            return None
        with self.lock:
            row = self.conn.execute(
                "SELECT status, trashed_at FROM files WHERE id = ?", (fid,)
            ).fetchone()
        if not row or row[0] != "trash":
            return "ゴミ箱の項目ではありません。"
        trashed_at = row[1]
        if trashed_at is None:
            return None
        elapsed = time.time() - float(trashed_at)
        need = float(config.TRASH_RETENTION_DAYS) * 86400.0
        if elapsed >= need:
            return None
        remain_sec = need - elapsed
        if remain_sec <= 86400:
            hours = max(1, math.ceil(remain_sec / 3600.0))
            tail = f"あとおおよそ {hours} 時間"
        else:
            days = max(1, math.ceil(remain_sec / 86400.0))
            tail = f"あとおおよそ {days} 日"
        return (
            f"安全のため、ゴミ箱に移してから {config.TRASH_RETENTION_DAYS} 日経過するまで完全削除できません。"
            f"（{tail}）"
        )

    def delete_file_record(self, fid: int) -> bool:
        with self.lock:
            try:
                self.conn.execute("DELETE FROM thumbnails WHERE file_id = ?", (fid,))
                self.conn.execute("DELETE FROM files WHERE id = ?", (fid,))
                self.conn.commit()
                return True
            except sqlite3.Error as e:
                logger.error(f"Failed to delete file record id={fid}: {e}")
                return False

    def permanently_delete_file(self, fid: int, force: bool = False) -> bool:
        if not force and not self.is_permanent_delete_allowed(fid):
            logger.warning(f"permanently_delete_file blocked by trash retention: fid={fid}")
            return False
        with self.lock:
            try:
                row = self.conn.execute("SELECT path FROM files WHERE id = ? AND status = 'trash'", (fid,)).fetchone()
                if not row:
                    return False
                path = row[0]
            except sqlite3.Error as e:
                logger.error(f"Database error in permanently_delete_file: {e}")
                return False
        if path and os.path.exists(path) and config.validate_path(path):
            try:
                os.remove(path)
                logger.info(f"Permanently deleted file: {path}")
            except (OSError, IOError) as e:
                logger.error(f"Failed to remove file {path}: {e}")
                return False
        return self.delete_file_record(fid)

    def record_custom_category(self, category_name: str) -> None:
        with self.lock:
            try:
                c = self.conn.cursor()
                c.execute('''INSERT INTO custom_categories (category_name, usage_count, last_used)
                             VALUES (?, 1, CURRENT_TIMESTAMP)
                             ON CONFLICT(category_name) DO UPDATE SET
                             usage_count = usage_count + 1,
                             last_used = CURRENT_TIMESTAMP''', (category_name,))
                self.conn.commit()
                logger.info(f"Database: Recorded custom category '{category_name}'")
            except sqlite3.Error as e:
                logger.error(f"Failed to record custom category: {e}")

    def get_popular_custom_categories(self, limit: int = 10) -> List[Tuple[str, int]]:
        with self.lock:
            try:
                c = self.conn.cursor()
                c.execute('''SELECT category_name, usage_count
                             FROM custom_categories
                             ORDER BY usage_count DESC, last_used DESC
                             LIMIT ?''', (limit,))
                return c.fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get popular custom categories: {e}")
                return []

    def add_custom_category(self, category_name: str) -> bool:
        with self.lock:
            try:
                c = self.conn.cursor()
                c.execute('''INSERT OR IGNORE INTO custom_categories (category_name, usage_count, last_used)
                             VALUES (?, 1, CURRENT_TIMESTAMP)''', (category_name,))
                self.conn.commit()
                return c.rowcount > 0
            except sqlite3.Error as e:
                logger.error(f"Failed to add custom category: {e}")
                return False

    def remove_custom_category(self, category_name: str) -> bool:
        with self.lock:
            try:
                c = self.conn.cursor()
                c.execute('DELETE FROM custom_categories WHERE category_name = ?', (category_name,))
                self.conn.commit()
                return c.rowcount > 0
            except sqlite3.Error as e:
                logger.error(f"Failed to remove custom category: {e}")
                return False

    def get_all_custom_categories(self) -> List[str]:
        with self.lock:
            try:
                c = self.conn.cursor()
                c.execute('SELECT category_name FROM custom_categories ORDER BY category_name')
                return [row[0] for row in c.fetchall()]
            except sqlite3.Error as e:
                logger.error(f"Failed to get all custom categories: {e}")
                return []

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

    @staticmethod
    def _is_video_entry(path: str, ext: Optional[str] = None) -> bool:
        e = (ext or os.path.splitext(path)[1]).lower()
        return e in config.VIDEO_EXTENSIONS

    def get_files_needing_embedding(
        self,
        model_name: str,
        limit: int = 256,
        after_id: int = 0,
        include_videos: bool = False,
    ) -> List[Tuple[int, str, str]]:
        """指定モデルの埋め込みが未計算のファイル (id, path, extension) を返す（既定は画像のみ）。"""
        root_path = self.get_setting("root_path")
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
                    if is_in_ai_folder(path, config.AI_FOLDER_PREFIX):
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
        """現在のライブラリに対する AI 埋め込み進捗を返す（既定は画像のみ・動画除外）。"""
        root_path = self.get_setting("root_path")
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
                excluded_ai = 0
                excluded_videos = 0
                for path, ext, eid, dim in rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_in_ai_folder(path, config.AI_FOLDER_PREFIX):
                        excluded_ai += 1
                        continue
                    if not include_videos and self._is_video_entry(path, ext):
                        excluded_videos += 1
                        continue
                    total += 1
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
                    if is_in_ai_folder(path, config.AI_FOLDER_PREFIX):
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

    def upsert_custom_category(self, category_name: str, prompt: Optional[str] = None) -> bool:
        """カスタムカテゴリを追加・更新する（任意で英語/日本語プロンプトを保存）。"""
        name = category_name.strip()
        if not name:
            return False
        prompt_val = prompt.strip() if isinstance(prompt, str) and prompt.strip() else None
        with self.lock:
            try:
                self.conn.execute(
                    """INSERT INTO custom_categories (category_name, prompt, usage_count, last_used)
                       VALUES (?, ?, 1, CURRENT_TIMESTAMP)
                       ON CONFLICT(category_name) DO UPDATE SET
                         prompt = COALESCE(excluded.prompt, custom_categories.prompt),
                         last_used = CURRENT_TIMESTAMP""",
                    (name, prompt_val),
                )
                self.conn.commit()
                return True
            except sqlite3.Error as e:
                logger.error(f"upsert_custom_category error: {e}")
                return False

    def get_custom_categories_with_prompts(self) -> List[dict]:
        """カスタムカテゴリ名とプロンプト一覧を返す。"""
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT category_name, prompt, usage_count
                       FROM custom_categories
                       ORDER BY usage_count DESC, category_name ASC"""
                ).fetchall()
                return [
                    {"name": r[0], "prompt": r[1], "usage_count": r[2]}
                    for r in rows
                ]
            except sqlite3.Error as e:
                logger.error(f"get_custom_categories_with_prompts error: {e}")
                return []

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

    def move_file_returning_dest(self, fid: int, src: str, folder: str) -> Optional[str]:
        """ファイルを folder へ移動し、実際の移動先パスを返す（失敗時は None）。"""
        if not config.validate_path(src) or not config.validate_path(folder):
            return None
        try:
            name = os.path.basename(src)
            dest = os.path.join(folder, name)
            if os.path.abspath(os.path.dirname(src)) == os.path.abspath(folder):
                return src
            if os.path.exists(dest):
                base, ext = os.path.splitext(name)
                dest = os.path.join(folder, f"{base}_{int(time.time())}{ext}")
            shutil.move(src, dest)
            with self.lock:
                self.conn.execute(
                    "UPDATE files SET path = ?, status = 'sorted', trashed_at = NULL WHERE id = ?",
                    (dest, fid),
                )
                self.conn.commit()
            return dest
        except Exception as e:
            logger.error(f"move_file_returning_dest error ({src} -> {folder}): {e}")
            return None

    def restore_moved_file(self, fid: int, current_path: str, original_path: str) -> bool:
        """Undo 用：移動済みファイルを元のパスへ戻し DB を更新する。"""
        if not config.validate_path(current_path) or not config.validate_path(original_path):
            return False
        if not os.path.exists(current_path):
            return False
        try:
            os.makedirs(os.path.dirname(original_path), exist_ok=True)
            target = original_path
            if os.path.exists(target) and os.path.abspath(target) != os.path.abspath(current_path):
                base, ext = os.path.splitext(os.path.basename(original_path))
                target = os.path.join(os.path.dirname(original_path), f"{base}_restored_{int(time.time())}{ext}")
            shutil.move(current_path, target)
            with self.lock:
                cur = self.conn.execute(
                    "UPDATE files SET path = ?, status = 'analyzed' WHERE id = ?",
                    (target, fid),
                )
                if cur.rowcount == 0:
                    # 再スキャンで _AI_* 配下のレコードが除外済みだった場合は再登録する
                    st = os.stat(target)
                    name = os.path.basename(target)
                    ext = os.path.splitext(name)[1].lower()
                    self.conn.execute(
                        "INSERT OR IGNORE INTO files (path, filename, extension, size, mtime, status) "
                        "VALUES (?, ?, ?, ?, ?, 'analyzed')",
                        (target, name, ext, st.st_size, os.path.getmtime(target)),
                    )
                self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"restore_moved_file error ({current_path} -> {original_path}): {e}")
            return False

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

    def load_all_faces(self, model_name: str) -> List[Tuple[int, int, str, str, float, float, float, float, float, bytes, Optional[int]]]:
        """現在のライブラリの全検出顔を返す。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT fc.id, fc.file_id, f.path, f.filename,
                              fc.bbox_x, fc.bbox_y, fc.bbox_w, fc.bbox_h,
                              fc.det_score, fc.embedding, fc.person_id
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
                    if is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                        continue
                    result.append(row)
                return result
            except sqlite3.Error as e:
                logger.error(f"load_all_faces error: {e}")
                return []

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

    def get_named_people(self) -> List[dict]:
        """ユーザーが名前を付けた（または非表示指定した）人物一覧を返す。"""
        with self.lock:
            try:
                rows = self.conn.execute(
                    """SELECT id, name, is_named, ignored, representative_face_id
                       FROM people
                       WHERE is_named = 1 OR ignored = 1
                       ORDER BY id ASC"""
                ).fetchall()
                return [
                    {
                        "id": r[0],
                        "name": r[1],
                        "is_named": bool(r[2]),
                        "ignored": bool(r[3]),
                        "representative_face_id": r[4],
                    }
                    for r in rows
                ]
            except sqlite3.Error as e:
                logger.error(f"get_named_people error: {e}")
                return []

    def replace_unnamed_people_and_assign(
        self,
        new_clusters: List[Tuple[str, int, List[int]]],
        existing_assignments: List[Tuple[int, int]],
    ) -> None:
        """
        未命名の自動人物クラスターを作り直し、顔への person_id 割り当てを一括保存する。
        ユーザーが名前を付けた人物（is_named=1）や非表示人物（ignored=1）は保護する。
        new_clusters: [(name, rep_face_id, [face_ids...]), ...]
        existing_assignments: [(person_id, face_id), ...]
        """
        now_ts = time.time()
        with self.lock:
            try:
                # 既存の未命名人物に紐づく顔の person_id をクリアして未命名人物を削除
                self.conn.execute(
                    """UPDATE faces SET person_id = NULL
                       WHERE person_id IN (SELECT id FROM people WHERE is_named = 0 AND ignored = 0)"""
                )
                self.conn.execute("DELETE FROM people WHERE is_named = 0 AND ignored = 0")

                if existing_assignments:
                    self.conn.executemany(
                        "UPDATE faces SET person_id = ? WHERE id = ?",
                        existing_assignments,
                    )

                for name, rep_face_id, face_ids in new_clusters:
                    cur = self.conn.execute(
                        """INSERT INTO people (name, is_named, ignored, representative_face_id, created_at)
                           VALUES (?, 0, 0, ?, ?)""",
                        (name, rep_face_id, now_ts),
                    )
                    pid = cur.lastrowid
                    self.conn.executemany(
                        "UPDATE faces SET person_id = ? WHERE id = ?",
                        [(pid, fid) for fid in face_ids],
                    )
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"replace_unnamed_people_and_assign error: {e}")
                raise

    def list_people_summary(self, include_ignored: bool = False) -> List[dict]:
        """人物ごとの件数・代表顔ID・サンプルファイルID一覧を返す。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                where = "" if include_ignored else "WHERE p.ignored = 0"
                people_rows = self.conn.execute(
                    f"""SELECT p.id, p.name, p.is_named, p.ignored, p.representative_face_id
                        FROM people p
                        {where}
                        ORDER BY p.is_named DESC, p.id ASC"""
                ).fetchall()

                face_rows = self.conn.execute(
                    """SELECT fc.person_id, fc.id, fc.file_id, f.path, f.filename, fc.det_score
                       FROM faces fc
                       INNER JOIN files f ON f.id = fc.file_id
                       WHERE fc.person_id IS NOT NULL AND f.status != 'trash'
                       ORDER BY fc.det_score DESC"""
                ).fetchall()

                by_person: Dict[int, List[Tuple[int, int, str, str, float]]] = {}
                for pid, face_id, file_id, path, fn, score in face_rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    if is_in_ai_folder(path, AI_PEOPLE_PREFIX):
                        continue
                    by_person.setdefault(pid, []).append((face_id, file_id, path, fn, score))

                result = []
                for pid, name, is_named, ignored, rep_face_id in people_rows:
                    entries = by_person.get(pid, [])
                    if not entries and not is_named:
                        continue
                    seen_files: Set[int] = set()
                    file_ids: List[int] = []
                    sample_items: List[dict] = []
                    for face_id, file_id, path, fn, score in entries:
                        if file_id in seen_files:
                            continue
                        seen_files.add(file_id)
                        file_ids.append(file_id)
                        if len(sample_items) < 10:
                            sample_items.append(
                                {
                                    "id": file_id,
                                    "face_id": face_id,
                                    "filename": fn,
                                    "path": path,
                                    "score": round(float(score), 3),
                                }
                            )
                    rep = rep_face_id if any(e[0] == rep_face_id for e in entries) else (entries[0][0] if entries else None)
                    result.append(
                        {
                            "id": pid,
                            "name": name,
                            "is_named": bool(is_named),
                            "ignored": bool(ignored),
                            "representative_face_id": rep,
                            "face_count": len(entries),
                            "photo_count": len(file_ids),
                            "file_ids": file_ids,
                            "items": sample_items,
                        }
                    )
                result.sort(key=lambda item: (not item["is_named"], -item["photo_count"], item["id"]))
                return result
            except sqlite3.Error as e:
                logger.error(f"list_people_summary error: {e}")
                return []

    def rename_person(self, person_id: int, new_name: str) -> bool:
        cleaned = new_name.strip()
        if not cleaned:
            return False
        with self.lock:
            try:
                cur = self.conn.execute(
                    "UPDATE people SET name = ?, is_named = 1, ignored = 0 WHERE id = ?",
                    (cleaned, person_id),
                )
                self.conn.commit()
                return cur.rowcount > 0
            except sqlite3.Error as e:
                logger.error(f"rename_person error: {e}")
                return False

    def set_person_ignored(self, person_id: int, ignored: bool) -> bool:
        with self.lock:
            try:
                cur = self.conn.execute(
                    "UPDATE people SET ignored = ? WHERE id = ?",
                    (1 if ignored else 0, person_id),
                )
                self.conn.commit()
                return cur.rowcount > 0
            except sqlite3.Error as e:
                logger.error(f"set_person_ignored error: {e}")
                return False

    def merge_people(self, target_person_id: int, source_person_ids: List[int]) -> int:
        """複数の人物クラスタを target_person_id へ統合する。"""
        sources = [int(pid) for pid in source_person_ids if int(pid) != int(target_person_id)]
        if not sources:
            return 0
        placeholders = ",".join("?" for _ in sources)
        with self.lock:
            try:
                cur = self.conn.execute(
                    f"UPDATE faces SET person_id = ? WHERE person_id IN ({placeholders})",
                    [target_person_id, *sources],
                )
                self.conn.execute(
                    f"DELETE FROM people WHERE id IN ({placeholders})",
                    sources,
                )
                self.conn.commit()
                return cur.rowcount
            except sqlite3.Error as e:
                logger.error(f"merge_people error: {e}")
                return 0

    def clear_face_data(self) -> dict:
        """顔スキャン結果と人物クラスタをすべてリセットする。"""
        with self.lock:
            try:
                c1 = self.conn.execute("DELETE FROM faces").rowcount
                c2 = self.conn.execute("DELETE FROM face_scans").rowcount
                c3 = self.conn.execute("DELETE FROM people").rowcount
                self.conn.commit()
                return {"faces": c1, "scans": c2, "people": c3}
            except sqlite3.Error as e:
                logger.error(f"clear_face_data error: {e}")
                return {"faces": 0, "scans": 0, "people": 0}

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

    def sync_folder_files_with_relink(
        self,
        folder_path: str,
        include_videos: bool = False,
    ) -> dict:
        """
        指定フォルダ直下の実ファイルを DB と同期する。
        エクスプローラーでフォルダ名を変更・移動した場合でも、ディスク上に無い旧レコードと
        (filename, size) が一致すれば同じ file_id のままパスをリリンクし、AI/顔データを維持する。
        """
        norm_dir = os.path.normpath(folder_path)
        if not os.path.isdir(norm_dir):
            return {"synced": 0, "relinked": 0, "inserted": 0}

        allowed = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
        disk_entries: List[Tuple[str, str, str, int, float]] = []
        try:
            for name in os.listdir(norm_dir):
                full = os.path.normpath(os.path.join(norm_dir, name))
                if not os.path.isfile(full):
                    continue
                ext = os.path.splitext(name)[1].lower()
                if ext not in allowed:
                    continue
                try:
                    st = os.stat(full)
                    disk_entries.append((full, name, ext, int(st.st_size), float(st.st_mtime)))
                except OSError:
                    continue
        except OSError as e:
            logger.error(f"sync_folder_files_with_relink listdir error: {e}")
            return {"synced": 0, "relinked": 0, "inserted": 0}

        relinked = 0
        inserted = 0
        with self.lock:
            try:
                existing_paths = {
                    os.path.normcase(os.path.normpath(r[0])): r[1]
                    for r in self.conn.execute("SELECT path, id FROM files").fetchall()
                }
                for full, name, ext, size, mtime in disk_entries:
                    key = os.path.normcase(full)
                    if key in existing_paths:
                        continue
                    # 同一ファイル名＋サイズで実体が消えている旧レコードがあればパスをリリンク
                    candidates = self.conn.execute(
                        "SELECT id, path, mtime FROM files WHERE filename = ? AND size = ? AND status != 'trash'",
                        (name, size),
                    ).fetchall()
                    matched_id: Optional[int] = None
                    for cid, old_path, old_mtime in candidates:
                        if old_path and not os.path.exists(old_path):
                            if old_mtime is None or abs(float(old_mtime) - mtime) <= 5.0:
                                matched_id = cid
                                break
                    if matched_id is not None:
                        self.conn.execute(
                            "UPDATE files SET path = ? WHERE id = ?",
                            (full, matched_id),
                        )
                        existing_paths[key] = matched_id
                        relinked += 1
                    else:
                        cur = self.conn.execute(
                            "INSERT OR IGNORE INTO files (path, filename, extension, size, mtime, status) "
                            "VALUES (?, ?, ?, ?, ?, 'analyzed')",
                            (full, name, ext, size, mtime),
                        )
                        if cur.rowcount > 0:
                            inserted += 1
                            existing_paths[key] = cur.lastrowid
                if relinked or inserted:
                    self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"sync_folder_files_with_relink db error: {e}")
        return {"synced": len(disk_entries), "relinked": relinked, "inserted": inserted}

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

    def close(self) -> None:
        if self.conn:
            try:
                self.conn.close()
                logger.info("Database connection closed")
            except sqlite3.Error as e:
                logger.error(f"Error closing database connection: {e}")
