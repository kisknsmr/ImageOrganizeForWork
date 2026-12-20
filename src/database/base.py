"""DatabaseManager の全部品が共有する土台。"""
import os
import sqlite3
from threading import RLock
from typing import Optional

from src.config import config


class DatabaseBase:
    """全部品の共通の土台。DatabaseManager が持つ属性の型と、複数の部品が使う道具を置く。"""

    db_path: str
    lock: RLock
    conn: Optional[sqlite3.Connection]

    @staticmethod
    def _is_video_entry(path: str, ext: Optional[str] = None) -> bool:
        e = (ext or os.path.splitext(path)[1]).lower()
        return e in config.VIDEO_EXTENSIONS
