"""DatabaseManager 本体: 全部品を1つに合体させ、接続を管理する。"""
import logging
import os
import sqlite3
from threading import RLock
from typing import Optional

from src.config import config

from .categories import CategoriesMixin
from .cleanup import CleanupMixin
from .embeddings import EmbeddingsMixin
from .exif_geo import ExifGeoMixin
from .faces import FacesMixin
from .file_ops import FileOpsMixin
from .file_queries import FileQueriesMixin
from .file_registry import FileRegistryMixin
from .move_history import MoveHistoryMixin
from .people import PeopleMixin
from .people_merges import PeopleMergesMixin
from .schema import SchemaMixin
from .settings import SettingsMixin
from .triage import TriageMixin
from .vault import VaultMixin

logger = logging.getLogger(__name__)


class DatabaseManager(
    SchemaMixin,
    SettingsMixin,
    FileRegistryMixin,
    FileQueriesMixin,
    TriageMixin,
    CleanupMixin,
    FileOpsMixin,
    CategoriesMixin,
    EmbeddingsMixin,
    MoveHistoryMixin,
    FacesMixin,
    PeopleMixin,
    PeopleMergesMixin,
    ExifGeoMixin,
    VaultMixin,
):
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

    def close(self) -> None:
        if self.conn:
            try:
                self.conn.close()
                logger.info("Database connection closed")
            except sqlite3.Error as e:
                logger.error(f"Error closing database connection: {e}")
