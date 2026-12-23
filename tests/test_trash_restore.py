"""
ゴミ箱から「元の場所へ戻す」のテスト。

以前は元の場所を覚えていなかったので、戻す先を毎回選ぶ必要があり、間違えて捨てると元通りにできなかった。
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from src.api import state
from src.api_server import app
from src.database import DatabaseManager
from src.services.scan_analyze_service import run_scan


class _TrashCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "library")
        self.trash = os.path.join(self.tmp.name, "trash")
        os.makedirs(self.root)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.addCleanup(self.db.close)
        self.db.set_setting("root_path", self.root)
        self.db.set_trash_folder(self.trash)

    def add(self, rel_path: str, content: str = "") -> tuple[int, str]:
        path = os.path.normpath(os.path.join(self.root, rel_path))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fp:
            fp.write(content or rel_path)
        self.db.insert_file(path, os.path.getsize(path), os.path.getmtime(path))
        return self.db.get_file_id_by_path(path), path

    def read(self, path: str) -> str:
        with open(path, encoding="utf-8") as fp:
            return fp.read()

    def row(self, fid: int) -> dict:
        return self.db.get_file_by_id(fid)


class TestRestoreFromTrash(_TrashCase):
    def test_photo_returns_to_where_it_was(self):
        fid, path = self.add("旅行/a.jpg", "photo")
        self.assertTrue(self.db.move_to_trash(fid))
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.row(fid)["trashed_from"], path)

        self.assertTrue(self.db.restore_from_trash(fid))
        self.assertEqual(self.read(path), "photo")
        self.assertEqual((self.row(fid)["path"], self.row(fid)["trashed_from"]), (path, None))
        self.assertEqual(os.listdir(self.trash), [])

    def test_the_sorted_mark_comes_back(self):
        """「未移動の写真のみ」の絞り込みが使う目印なので、捨てて戻しても変えない"""
        for status in ("sorted", "analyzed", "unprocessed"):
            with self.subTest(status=status):
                fid, _path = self.add(f"{status}.jpg")
                with self.db.lock:
                    self.db.conn.execute("UPDATE files SET status = ? WHERE id = ?", (status, fid))
                    self.db.conn.commit()
                self.db.move_to_trash(fid)
                self.assertEqual(self.row(fid)["status"], "trash")
                self.db.restore_from_trash(fid)
                self.assertEqual(self.row(fid)["status"], status)

    def test_removed_folder_is_made_again(self):
        fid, path = self.add("旅行/京都/a.jpg")
        self.db.move_to_trash(fid)
        shutil.rmtree(os.path.join(self.root, "旅行"))
        self.assertTrue(self.db.restore_from_trash(fid))
        self.assertTrue(os.path.exists(path))

    def test_photo_that_took_the_place_is_not_overwritten(self):
        fid, path = self.add("a.jpg", "old")
        self.db.move_to_trash(fid)
        other, _path = self.add("a.jpg", "new")
        self.assertTrue(self.db.restore_from_trash(fid))
        self.assertEqual(self.read(path), "new")
        self.assertEqual(self.read(self.row(fid)["path"]), "old")
        self.assertEqual(os.path.dirname(self.row(fid)["path"]), self.root)
        self.assertEqual(self.row(other)["path"], path)

    def test_trashing_twice_does_not_forget_the_place(self):
        fid, path = self.add("a.jpg")
        self.db.move_to_trash(fid)
        self.assertTrue(self.db.move_to_trash(fid))
        self.assertTrue(self.db.restore_from_trash(fid))
        self.assertTrue(os.path.exists(path))

    def test_importing_again_does_not_forget_the_place(self):
        for trash in (self.trash, os.path.join(self.root, "_TrashBox")):
            with self.subTest(trash=os.path.basename(trash)):
                self.db.set_trash_folder(trash)
                fid, path = self.add("旅行/a.jpg")
                self.db.move_to_trash(fid)
                run_scan(self.db, self.root)
                self.assertTrue(self.db.restore_from_trash(fid))
                self.assertEqual(self.row(fid)["path"], path)

    def test_unknown_place_is_refused_and_photo_stays(self):
        """元の場所を記録する前に捨てた写真は、行き先を選んで戻してもらう"""
        fid, _path = self.add("a.jpg")
        self.db.move_to_trash(fid)
        with self.db.lock:
            self.db.conn.execute("UPDATE files SET trashed_from = NULL WHERE id = ?", (fid,))
            self.db.conn.commit()
        self.assertFalse(self.db.restore_from_trash(fid))
        self.assertTrue(os.path.exists(self.row(fid)["path"]))
        self.assertEqual(self.row(fid)["status"], "trash")

    def test_photo_moved_out_by_hand_is_left_alone(self):
        fid, _path = self.add("a.jpg")
        self.db.move_to_trash(fid)
        album = os.path.join(self.root, "album")
        os.makedirs(album)
        self.assertTrue(self.db.move_file_to_folder(fid, self.row(fid)["path"], album))
        self.assertIsNone(self.row(fid)["trashed_from"])
        self.assertFalse(self.db.restore_from_trash(fid))
        self.assertTrue(os.path.exists(os.path.join(album, "a.jpg")))


class TestBatchRestoreApi(_TrashCase):
    def setUp(self):
        super().setUp()
        original = state.db
        state.db = self.db
        self.addCleanup(setattr, state, "db", original)
        self.client = TestClient(app)

    def test_restores_what_it_can_and_reports_the_rest(self):
        ids = [self.add(f"{name}.jpg")[0] for name in ("a", "b", "c")]
        self.client.post("/api/files/batch-trash", json={"file_ids": ids[:2]})
        res = self.client.post("/api/files/batch-restore", json={"file_ids": ids}).json()
        self.assertEqual(res, {"ok": True, "restored": 2, "failed_ids": [ids[2]]})
        self.assertEqual(sorted(os.listdir(self.root)), ["a.jpg", "b.jpg", "c.jpg"])


if __name__ == "__main__":
    unittest.main()
