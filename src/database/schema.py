"""DatabaseManager の部品: 表（テーブル）の作成と、既存 DB への項目の追加。"""
import logging
import sqlite3

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class SchemaMixin(DatabaseBase):
    """表（テーブル）の作成と、既存 DB への項目の追加"""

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
