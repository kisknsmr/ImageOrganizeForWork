"""
重複の画面が受け取る組のテスト。

簡易判定は先頭 8KB とサイズしか比べない。1 クリックで捨てられるのは、最後まで比べて同じだった組だけにする。
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from src.api import state
from src.api_server import app
from src.database import DatabaseManager
from src.services.duplicate_service import run_full_hash
from src.services.scan_analyze_service import run_analyze, run_scan

HEAD = b"same header" * 1000  # 8KB を超える共通部分


class TestDuplicateGroups(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "library")
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.addCleanup(self.db.close)
        self.db.set_setting("root_path", self.root)
        original = state.db
        state.db = self.db
        self.addCleanup(setattr, state, "db", original)
        self.client = TestClient(app)

    def library(self, files: dict[str, bytes]) -> None:
        for rel_path, content in files.items():
            path = os.path.join(self.root, rel_path)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fp:
                fp.write(content)
        run_scan(self.db, self.root)
        run_analyze(self.db)

    def groups(self) -> list[dict]:
        return self.client.get("/api/duplicates").json()["groups"]

    @staticmethod
    def names(group: dict) -> list[str]:
        return sorted(item["filename"] for item in group["items"])

    def test_same_beginning_is_not_enough(self):
        self.library({"a.jpg": HEAD + b"1", "b.jpg": HEAD + b"1", "c.jpg": HEAD + b"2"})
        before = self.groups()
        self.assertEqual([(self.names(g), g["verified"]) for g in before], [(["a.jpg", "b.jpg", "c.jpg"], False)])

        run_full_hash(self.db)
        after = self.groups()
        self.assertEqual([(self.names(g), g["verified"]) for g in after], [(["a.jpg", "b.jpg"], True)])

    def test_group_disappears_when_nothing_really_matches(self):
        self.library({"a.jpg": HEAD + b"1", "b.jpg": HEAD + b"2"})
        run_full_hash(self.db)
        self.assertEqual(self.groups(), [])

    def test_keeps_the_original_rather_than_the_copy(self):
        for names, expected in (
            (("photo.jpg", "photo - コピー.jpg"), "photo.jpg"),
            (("photo (1).jpg", "photo.jpg"), "photo.jpg"),
            (("photo_1.jpg", "photo.jpg"), "photo.jpg"),
        ):
            with self.subTest(names=names):
                self.library({f"{names[0]}.d/{name}": repr(names).encode() for name in names})
                group = next(g for g in self.groups() if set(self.names(g)) == set(names))
                best = next(item for item in group["items"] if item["id"] == group["best_id"])
                self.assertEqual(best["filename"], expected)

    def test_keeps_the_sorted_one(self):
        """未分類と分類済みフォルダの両方にあるなら、分類済みを残す"""
        self.library({"未分類/a.jpg": HEAD, "食事/a.jpg": HEAD})
        fid = self.db.get_file_id_by_path(os.path.normpath(os.path.join(self.root, "食事/a.jpg")))
        with self.db.lock:
            self.db.conn.execute("UPDATE files SET status = 'sorted' WHERE id = ?", (fid,))
            self.db.conn.commit()
        self.assertEqual(self.groups()[0]["best_id"], fid)


if __name__ == "__main__":
    unittest.main()
