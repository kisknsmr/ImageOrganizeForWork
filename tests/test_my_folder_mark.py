"""
自分で作ったフォルダの印（_MY_）のテスト。

守るべき性質:
  - _MY_ で始まるフォルダの写真は、AI 自動分類・日時まとめ・関連写真の引き寄せの対象にしない
  - ただし取り込みはする。ライブラリに無いと、重複・ピンボケ・人物などの整理から漏れるため
  - 開発者モード（_AI_ も対象）を ON にしても、対象外のまま。人が決めた分類を AI が崩さないため
  - 対象外でも、写真の記録（AI・顔・撮影日時）は消えない
"""
import os
import unittest

from src.services import organize_service, preprocess_service
from src.services.ai_review_service import list_sorted_folders
from src.services.cross_event_service import build_cross_events, list_cross_folders
from src.services.scan_analyze_service import compare_with_disk, run_scan
from src.utils import is_in_skipped_folder, is_skipped_dirname
from tests.test_ai_folder_mode import MODEL, _LibraryCase

HOUR = 3600.0
BASE_TS = 1700000000.0


class TestMarkNames(unittest.TestCase):
    def test_both_marks_are_skipped(self):
        self.assertTrue(is_skipped_dirname("_MY_仕事用"))
        self.assertTrue(is_skipped_dirname("_AI_ゴルフ"))
        self.assertFalse(is_skipped_dirname("仕事用"))
        self.assertFalse(is_skipped_dirname("MY_仕事用"))

    def test_my_mark_is_skipped_whatever_the_ai_prefix_is(self):
        self.assertTrue(is_skipped_dirname("_MY_仕事用", "_AI_人物_"))
        self.assertFalse(is_skipped_dirname("_AI_ゴルフ", "_AI_人物_"))

    def test_only_folder_names_count(self):
        self.assertTrue(is_in_skipped_folder(os.path.join("C:\\p", "_MY_仕事用", "2026", "a.jpg")))
        self.assertFalse(is_in_skipped_folder(os.path.join("C:\\p", "仕事", "_MY_a.jpg")))
        self.assertFalse(is_in_skipped_folder(""))


class TestMyFoldersAreLeftAlone(_LibraryCase):
    def both_modes(self):
        """開発者モードの OFF と ON の両方で確かめる"""
        for enabled in (False, True):
            self.db.set_include_ai_folders(enabled)
            yield enabled

    def test_scan_imports_them_and_keeps_their_records(self):
        fid = self.add("カテゴリー別/_MY_仕事用/a.jpg")
        self.write("_MY_趣味/put_by_hand.jpg")
        self.write("x.jpg")
        for _ in self.both_modes():
            run_scan(self.db, self.root)
            self.assertEqual(
                self.registered(), {"カテゴリー別/_MY_仕事用/a.jpg", "_MY_趣味/put_by_hand.jpg", "x.jpg"})
            self.assertEqual(compare_with_disk(self.db, self.root)["disk_count"], 3)
            self.assertEqual(self.db.get_root_scope_stats(self.root)["unsorted"], 1)
            self.assertEqual({os.path.basename(r[1]) for r in self.db.get_files_needing_embedding(MODEL)},
                             {"put_by_hand.jpg", "x.jpg"})
        with self.db.lock:
            left = self.db.conn.execute(
                "SELECT COUNT(*) FROM file_embeddings WHERE file_id = ?", (fid,)).fetchone()[0]
        self.assertEqual(left, 1)

    def test_auto_classification_ignores_them(self):
        self.add("_MY_仕事用/a.jpg", axis=0)
        free = self.add("b.jpg", axis=0)
        for _ in self.both_modes():
            found = [fid for c in self.discover()["categories"] for fid in c["file_ids"]]
            self.assertEqual(found, [free])
            self.assertEqual(self.db.get_embedding_stats(MODEL)["samples"], 1)

    def test_preprocess_leaves_them_in_place(self):
        self.write("_MY_仕事用/a.jpg")
        self.write("b.jpg")
        targets = preprocess_service.collect_targets(self.root)
        self.assertEqual(len(targets), 1)

    def test_date_groups_leave_them_in_place(self):
        self.add("_MY_仕事用/a.jpg")
        free = self.add("b.jpg")
        groups = organize_service.build_time_groups(self.db, unit="day")
        self.assertEqual([g["file_ids"] for g in groups], [[free]])

    def test_event_does_not_pull_photos_out_of_them(self):
        def at(rel, hours):
            fid = self.add(rel)
            self.db.save_file_exif_batch([(fid, BASE_TS + hours * HOUR, "exif", None, None)])
            return fid

        at("_AI_ゴルフ/1.jpg", 0)
        at("_AI_ゴルフ/2.jpg", 1)
        at("_MY_仕事用/w.jpg", 0.5)
        free = at("other/o.jpg", 0.5)
        for source, expected in (("all", [free]), ("unsorted", [free]), ("ai_only", [])):
            with self.subTest(source=source):
                preview = build_cross_events(
                    self.db, os.path.join(self.root, "_AI_ゴルフ"), pull_source=source)
                self.assertEqual(preview["events"][0]["companion_file_ids"], expected)

    def test_they_can_be_opened_from_the_folder_lists(self):
        self.add("カテゴリー別/_MY_仕事用/a.jpg")
        self.add("カテゴリー別/_AI_ゴルフ/b.jpg")
        self.add("other/c.jpg")
        kinds = {f["theme_label"]: (f["is_ai_folder"], f["is_my_folder"]) for f in list_cross_folders(self.db)}
        self.assertEqual(kinds, {"仕事用": (False, True), "ゴルフ": (True, False), "other": (False, False)})
        review = {f["display_name"]: f["kind"] for f in list_sorted_folders(self.db)}
        self.assertEqual(review, {"仕事用": "mine", "ゴルフ": "category"})

    def test_photo_returned_to_them_stays_sorted(self):
        fid = self.add("_MY_仕事用/a.jpg")
        home = self.db.get_file_by_id(fid)["path"]
        away = self.db.move_file_returning_dest(fid, home, os.path.join(self.root, "_AI_ゴルフ"))
        self.assertTrue(self.db.restore_moved_file(fid, away, home))
        self.assertEqual(self.db.get_file_by_id(fid)["status"], "sorted")


if __name__ == "__main__":
    unittest.main()
