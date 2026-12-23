"""
「重複・ピンボケ・類似」の解析が、対象の写真を取りこぼさないことのテスト。

以前は status の 1 つの欄が「解析したか」と「仕分けたか」を兼ねていたため、
解析の前に移動した写真は、以後ずっと解析されなかった（実データで約 21,000 枚）。
解析したかどうかは analyzed_at だけで判断する。
"""
import os
import sqlite3
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import config
from src.database import DatabaseManager
from src.services.scan_analyze_service import run_analyze, run_scan


def _photo(seed: int, blurred: bool = False):
    rng = np.random.default_rng(seed)
    img = cv2.resize(rng.integers(0, 255, (30, 40, 3), np.uint8), (400, 300), interpolation=cv2.INTER_NEAREST)
    return cv2.GaussianBlur(img, (0, 0), 20) if blurred else img


class _LibraryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "library")
        os.makedirs(self.root)
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.db = DatabaseManager(self.db_path)
        self.addCleanup(lambda: self.db.close())
        self.db.set_setting("root_path", self.root)

    def write(self, rel_path: str, img) -> str:
        path = os.path.normpath(os.path.join(self.root, rel_path))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        ok, buf = cv2.imencode(".jpg", img)
        assert ok
        buf.tofile(path)
        return path

    def fid(self, path: str) -> int:
        return self.db.get_file_id_by_path(path)

    def row(self, fid: int) -> dict:
        return self.db.get_file_by_id(fid)


class TestMovedBeforeAnalysis(_LibraryCase):
    def setUp(self):
        super().setUp()
        self.paths = [
            self.write("a.jpg", _photo(1)),
            self.write("sub/a_copy.jpg", _photo(1)),
            self.write("blurry.jpg", _photo(2, blurred=True)),
        ]
        run_scan(self.db, self.root)
        self.ids = [self.fid(p) for p in self.paths]
        self.dest = os.path.join(self.root, "_AI_ゴルフ")
        os.makedirs(self.dest)
        for fid, path in zip(self.ids, self.paths):
            self.db.move_file_returning_dest(fid, path, self.dest)

    def test_moved_files_count_as_not_analyzed(self):
        self.assertEqual(self.db.get_unprocessed_count(), 3)
        stats = self.db.get_library_stats()
        self.assertEqual((stats["total"], stats["analyzed"], stats["unprocessed"]), (3, 0, 3))
        scope = self.db.get_root_scope_stats(self.root)
        self.assertEqual((scope["analyzed"], scope["unprocessed"]), (0, 3))

    def test_analysis_finds_duplicates_blur_and_similar(self):
        result = run_analyze(self.db)
        self.assertEqual((result["processed"], result["total"]), (3, 3))
        self.assertEqual([sorted(ids) for _h, _s, ids in self.db.get_duplicate_groups()], [sorted(self.ids[:2])])
        self.assertEqual([fid for fid, _p in self.db.get_blurry_files(config.DEFAULT_BLUR_THRESHOLD)], [self.ids[2]])
        self.assertEqual(len(self.db.get_files_with_phash()), 3)
        self.assertEqual(self.db.get_library_stats()["analyzed"], 3)

    def test_analysis_keeps_the_sorted_mark(self):
        """「未分類だけを対象にする」絞り込みが使う目印なので、解析で消さない"""
        run_analyze(self.db)
        self.assertEqual({self.row(fid)["status"] for fid in self.ids}, {"sorted"})


class TestOtherRoutesIntoTheLibrary(_LibraryCase):
    def test_folder_sync_registers_files_as_not_analyzed(self):
        path = self.write("_AI_海/x.jpg", _photo(3))
        self.db.sync_folder_files_with_relink(os.path.dirname(path))
        self.assertEqual(self.db.get_unprocessed_count(), 1)
        run_analyze(self.db)
        self.assertIsNotNone(self.row(self.fid(path))["hash_value"])

    def test_undo_before_analysis_leaves_file_pending(self):
        path = self.write("x.jpg", _photo(3))
        run_scan(self.db, self.root)
        fid = self.fid(path)
        dest = os.path.join(self.root, "_AI_海")
        os.makedirs(dest)
        moved = self.db.move_file_returning_dest(fid, path, dest)
        self.assertTrue(self.db.restore_moved_file(fid, moved, path))
        self.assertEqual(self.db.get_unprocessed_count(), 1)
        self.assertNotEqual(self.row(fid)["status"], "sorted")

    def test_unreadable_file_is_tried_once(self):
        path = os.path.join(self.root, "broken.jpg")
        with open(path, "wb") as fp:
            fp.write(b"not a photo")
        run_scan(self.db, self.root)
        self.assertEqual(run_analyze(self.db)["processed"], 1)
        self.assertEqual(self.db.get_unprocessed_count(), 0)


class TestChangedFiles(_LibraryCase):
    def setUp(self):
        super().setUp()
        self.path = self.write("x.jpg", _photo(4))
        run_scan(self.db, self.root)
        run_analyze(self.db)
        self.id = self.fid(self.path)

    def test_edited_photo_is_analyzed_again(self):
        before = self.row(self.id)
        self.db.update_full_hash(self.id, "old-full-hash")
        self.write("x.jpg", _photo(4, blurred=True))
        os.utime(self.path, (1900000000, 1900000000))

        result = run_scan(self.db, self.root)
        self.assertEqual(result["changed"], 1)
        self.assertEqual(self.db.get_unprocessed_count(), 1)
        self.assertIsNone(self.row(self.id)["full_hash"])
        self.assertIsNone(self.db.get_thumbnail(self.id))

        run_analyze(self.db)
        after = self.row(self.id)
        self.assertNotEqual(after["hash_value"], before["hash_value"])
        self.assertEqual(after["size"], os.path.getsize(self.path))
        self.assertLess(after["blur_score"], before["blur_score"])

    def test_untouched_photo_is_not_analyzed_again(self):
        self.assertEqual(run_scan(self.db, self.root)["changed"], 0)
        self.assertEqual(self.db.get_unprocessed_count(), 0)

    def test_photo_missing_during_analysis_is_retried_once_it_is_back(self):
        """外付けドライブが外れていた間に解析した写真が、永久に対象外にならないこと"""
        self.db.reset_analysis_under_root(self.root)
        away = self.path + ".away"
        os.rename(self.path, away)
        run_analyze(self.db)
        self.assertEqual(self.db.get_unprocessed_count(), 0)
        os.rename(away, self.path)
        run_scan(self.db, self.root)
        self.assertEqual(self.db.get_unprocessed_count(), 1)


class TestReset(_LibraryCase):
    def test_reset_covers_sorted_files_and_keeps_their_mark(self):
        path = self.write("x.jpg", _photo(5))
        run_scan(self.db, self.root)
        fid = self.fid(path)
        dest = os.path.join(self.root, "_AI_海")
        os.makedirs(dest)
        self.db.move_file_returning_dest(fid, path, dest)
        run_analyze(self.db)
        self.assertEqual(self.db.reset_analysis_under_root(self.root), 1)
        self.assertEqual(self.db.get_unprocessed_count(), 1)
        self.assertEqual(self.row(fid)["status"], "sorted")

    def test_reset_handles_more_files_than_sqlite_accepts_at_once(self):
        with self.db.lock:
            self.db.conn.executemany(
                "INSERT INTO files (path, filename, extension, size, mtime, status, hash_value, analyzed_at) "
                "VALUES (?, 'x.jpg', '.jpg', 1, 0, 'analyzed', 'h', 1)",
                [(os.path.join(self.root, f"{i}.jpg"),) for i in range(40000)])
            self.db.conn.commit()
        self.assertEqual(self.db.reset_analysis_under_root(self.root), 40000)


class TestUpgradeFromOldDatabase(_LibraryCase):
    """更新前の DB を開いたとき、解析済みの写真はそのまま、取りこぼしだけが未解析に戻ること"""

    def test_only_files_without_results_become_pending(self):
        self.db.close()
        old = sqlite3.connect(self.db_path)
        old.execute("DROP INDEX idx_analyzed_at")
        old.execute("ALTER TABLE files DROP COLUMN analyzed_at")
        rows = [("done.jpg", "analyzed", "h1"), ("done_sorted.jpg", "sorted", "h2"),
                ("too_big.jpg", "skipped", None), ("broken.jpg", "error", None),
                ("lost_sorted.jpg", "sorted", None), ("lost_synced.jpg", "analyzed", None),
                ("new.jpg", "unprocessed", None)]
        old.executemany(
            "INSERT INTO files (path, filename, extension, size, mtime, status, hash_value) "
            "VALUES (?, ?, '.jpg', 1, 0, ?, ?)",
            [(os.path.join(self.root, n), n, s, h) for n, s, h in rows])
        old.commit()
        old.close()

        self.db = DatabaseManager(self.db_path)
        pending = {os.path.basename(p) for _i, p, _e, _s in self.db.get_unprocessed_files()}
        self.assertEqual(pending, {"lost_sorted.jpg", "lost_synced.jpg", "new.jpg"})


if __name__ == "__main__":
    unittest.main()
