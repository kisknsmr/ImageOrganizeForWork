"""DatabaseManager の部品: カスタムカテゴリの記録。"""
import logging
import sqlite3
from typing import List, Optional, Tuple

from .base import DatabaseBase

logger = logging.getLogger(__name__)


class CategoriesMixin(DatabaseBase):
    """カスタムカテゴリの記録"""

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
