"""
ファイル移動で写真が失われないことのテスト。

守るべき性質:
  - 同じ名前の写真を続けて何枚動かしても、1 枚も上書きされない
  - 「元に戻す」に失敗した写真の履歴は残り、あとでもう一度戻せる
  - 移動したあとに別の分類へ動かし直した写真も、最初の場所へ戻せる
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.database import DatabaseManager
from src.services import ai_category_service
from src.services.preprocess_service import remove_empty_dirs


class _LibraryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "library")
        os.makedirs(self.root)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.addCleanup(self.db.close)
        self.db.set_setting("root_path", self.root)
        self.db.set_trash_folder(os.path.join(self.tmp.name, "trash"))

    def add(self, rel_path: str, content: str) -> int:
        path = os.path.normpath(os.path.join(self.root, rel_path))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fp:
            fp.write(content)
        self.db.insert_file(path, len(content), 1700000000.0)
        return self.db.get_file_id_by_path(path)

    def path_of(self, fid: int) -> str:
        return self.db.get_file_by_id(fid)["path"]

    def content_of(self, fid: int) -> str:
        with open(self.path_of(fid)) as fp:
            return fp.read()


class TestUndoAfterEmptyFoldersWereRemoved(_LibraryCase):
    def test_original_folder_is_created_again(self):
        fid = self.add("旅行/2024/a.jpg", "photo")
        batch = ai_category_service.apply_category_plan(
            self.db, self.root, [{"name": "海", "file_ids": [fid]}])["batch_id"]
        self.assertEqual(remove_empty_dirs(self.root)["removed"], 2)
        ai_category_service.undo_move_batch(self.db, batch)
        self.assertEqual(os.path.relpath(self.path_of(fid), self.root), os.path.join("旅行", "2024", "a.jpg"))
        self.assertEqual(self.content_of(fid), "photo")


class TestUndoNeverMovesAnotherPhoto(_LibraryCase):
    """取り消す写真が別の場所へ移ったあと、元の行き先に同名の別の写真が入っている場合"""

    def classify(self, name: str, fid: int) -> str:
        return ai_category_service.apply_category_plan(
            self.db, self.root, [{"name": name, "file_ids": [fid]}])["batch_id"]

    def setUp(self):
        super().setUp()
        self.first, self.second = self.add("x/a.jpg", "first"), self.add("y/a.jpg", "second")
        self.batch = self.classify("海", self.first)

    def test_after_it_was_classified_again(self):
        self.classify("山", self.first)
        self.classify("海", self.second)
        ai_category_service.undo_move_batch(self.db, self.batch)
        self.assertEqual((self.content_of(self.first), self.content_of(self.second)), ("first", "second"))
        self.assertEqual(os.path.relpath(self.path_of(self.first), self.root), os.path.join("x", "a.jpg"))
        self.assertIn("_AI_海", self.path_of(self.second))

    def test_after_it_was_trashed(self):
        self.db.move_to_trash(self.first)
        self.classify("海", self.second)
        result = ai_category_service.undo_move_batch(self.db, self.batch)
        self.assertEqual(result["failed_ids"], [self.first])
        self.assertIn("_AI_海", self.path_of(self.second))
        self.assertEqual(self.content_of(self.second), "second")


class TestSameNameFilesAreNeverOverwritten(_LibraryCase):
    """別々のフォルダにある同名 5 枚を続けて動かす（スマホの写真で普通に起きる）"""

    def setUp(self):
        super().setUp()
        self.ids = [self.add(f"day{i}/IMG_0001.jpg", f"photo{i}") for i in range(5)]
        self.dest = os.path.join(self.root, "dest")
        os.makedirs(self.dest)

    def assert_all_survive(self):
        self.assertEqual([self.content_of(fid) for fid in self.ids], [f"photo{i}" for i in range(5)])

    def test_move_file_to_folder(self):
        results = [self.db.move_file_to_folder(fid, self.path_of(fid), self.dest) for fid in self.ids]
        self.assertEqual(results, [True] * 5)
        self.assert_all_survive()

    def test_move_file_returning_dest(self):
        dests = [self.db.move_file_returning_dest(fid, self.path_of(fid), self.dest) for fid in self.ids]
        self.assertEqual(dests, [self.path_of(fid) for fid in self.ids])
        self.assert_all_survive()

    def test_move_to_trash(self):
        results = [self.db.move_to_trash(fid) for fid in self.ids]
        self.assertEqual(results, [True] * 5)
        self.assert_all_survive()

    def test_restore_moved_file_when_original_place_is_taken(self):
        home = os.path.join(self.root, "home", "IMG_0001.jpg")
        self.add("home/IMG_0001.jpg", "occupant")
        results = [self.db.restore_moved_file(fid, self.path_of(fid), home) for fid in self.ids]
        self.assertEqual(results, [True] * 5)
        self.assert_all_survive()
        with open(home) as fp:
            self.assertEqual(fp.read(), "occupant")

    def test_destination_known_to_db_but_gone_from_disk(self):
        """外部で消された写真の記録が移動先の名前を使っていても、移動は成功し記録もずれない"""
        ghost = self.add("dest/IMG_0001.jpg", "ghost")
        os.remove(self.path_of(ghost))
        self.assertTrue(self.db.move_file_to_folder(self.ids[0], self.path_of(self.ids[0]), self.dest))
        self.assertEqual(self.content_of(self.ids[0]), "photo0")


class TestUndoKeepsWhatItCouldNotRestore(_LibraryCase):
    def _classify(self, name: str, ids: list) -> str:
        result = ai_category_service.apply_category_plan(
            self.db, self.root, [{"name": name, "file_ids": ids}])
        return result["batch_id"]

    def test_failed_item_can_be_undone_later(self):
        a, b = self.add("raw/a.jpg", "A"), self.add("raw/b.jpg", "B")
        batch = self._classify("ゴルフ", [a, b])
        away = os.path.join(self.tmp.name, "b_away.jpg")
        moved_b = self.path_of(b)
        os.rename(moved_b, away)

        first = ai_category_service.undo_move_batch(self.db, batch)
        self.assertEqual((first["restored"], first["failed_ids"]), (1, [b]))

        os.makedirs(os.path.dirname(moved_b), exist_ok=True)
        os.rename(away, moved_b)
        second = ai_category_service.undo_move_batch(self.db, batch)
        self.assertEqual((second["restored"], second["failed_ids"]), (1, []))
        self.assertEqual(self.path_of(b), os.path.join(self.root, "raw", "b.jpg"))

    def test_file_reclassified_later_returns_to_its_first_home(self):
        fid = self.add("raw/a.jpg", "A")
        first = self._classify("ゴルフ", [fid])
        second = self._classify("海・ビーチ", [fid])

        result = ai_category_service.undo_move_batch(self.db, first)
        self.assertEqual((result["restored"], result["failed_ids"]), (1, []))
        self.assertEqual(self.path_of(fid), os.path.join(self.root, "raw", "a.jpg"))

        # 途中の移動の履歴は用済み。残っていると、後で「元に戻す」と分類先へ逆戻りする
        ai_category_service.undo_move_batch(self.db, second)
        self.assertEqual(self.path_of(fid), os.path.join(self.root, "raw", "a.jpg"))


if __name__ == "__main__":
    unittest.main()
