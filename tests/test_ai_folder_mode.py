"""
「_AI_ フォルダも対象にする」モード（開発者モード）と、再取り込みで記録が消えないことのテスト。

守るべき性質:
  - モードが OFF でも、再取り込みで _AI_ フォルダ内の写真の記録（AI・顔・撮影日時）は消えない
  - 取り込みは、モードに関係なく _AI_・_MY_ フォルダの写真もライブラリに入れる
  - ON にすると、AI 自動分類が _AI_ フォルダの中も対象にする
  - 人物フォルダ（_AI_人物_*）と、近道として作ったリンクは、ON でも対象にしない（同じ写真が二重になるため）
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.database import DatabaseManager
from src.services import ai_category_service
from src.services.scan_analyze_service import compare_with_disk, run_scan

try:
    from fastapi.testclient import TestClient

    from src.api import state
    from src.api_server import app

    DEPS_AVAILABLE, IMPORT_ERROR = True, ""
except ImportError as exc:  # pragma: no cover
    DEPS_AVAILABLE, IMPORT_ERROR = False, str(exc)

MODEL = ai_category_service.MODEL_ID


class _FakeClipEngine:
    """「ゴルフ」と「食事・料理」だけを見分ける、軽い代役（本物は数百 MB のモデルが要る）"""

    def encode_texts(self, prompts):
        out = np.zeros((len(prompts), 512), dtype=np.float32)
        for i, prompt in enumerate(prompts):
            text = prompt.lower()
            axis = 0 if "golf" in text else 1 if ("food" in text or "meal" in text) else 100 + i % 300
            out[i, axis] = 1.0
        return out


class _LibraryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "library")
        os.makedirs(self.root)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.addCleanup(self.db.close)
        self.db.set_setting("root_path", self.root)

    def write(self, rel_path: str) -> str:
        path = os.path.normpath(os.path.join(self.root, rel_path))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fp:
            fp.write(rel_path.encode("utf-8"))
        return path

    def add(self, rel_path: str, axis: int = 0) -> int:
        path = self.write(rel_path)
        self.db.insert_file(path, os.path.getsize(path), os.path.getmtime(path))
        fid = self.db.get_file_id_by_path(path)
        vec = np.zeros(512, dtype=np.float32)
        vec[axis] = 1.0
        self.db.save_embeddings_batch([(fid, MODEL, 512, vec.tobytes())])
        return fid

    def registered(self) -> set:
        return {os.path.relpath(p, self.root).replace(os.sep, "/") for p in self.db.get_all_files()}

    def discover(self, **kwargs) -> dict:
        return ai_category_service.discover_categories(
            self.db, min_category_count=1, include_unknown_clusters=False,
            engine=_FakeClipEngine(), **kwargs)


class TestRescanKeepsAiFolderRecords(_LibraryCase):
    def test_records_and_ids_survive_a_rescan(self):
        fid = self.add("カテゴリー別/_AI_ゴルフ/a.jpg")
        self.db.save_file_exif_batch([(fid, 1.0, "exif", None, None)])
        self.db.save_face_scan_batch("m", [(fid, 1)], [(fid, 0, 0, 1, 1, 0.9, b"v")])
        self.write("new.jpg")

        result = run_scan(self.db, self.root)

        self.assertEqual((result["registered"], result["removed"]), (1, 0))
        self.assertEqual(self.db.get_file_by_id(fid)["filename"], "a.jpg")
        with self.db.lock:
            for table in ("file_embeddings", "file_exif", "faces", "face_scans"):
                left = self.db.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE file_id = ?", (fid,)).fetchone()[0]
                self.assertEqual(left, 1, table)

    def test_photo_really_deleted_from_ai_folder_is_cleaned_up(self):
        self.add("_AI_ゴルフ/kept.jpg")
        gone = self.add("_AI_ゴルフ/gone.jpg")
        os.remove(self.db.get_file_by_id(gone)["path"])
        run_scan(self.db, self.root)
        self.assertEqual(self.registered(), {"_AI_ゴルフ/kept.jpg"})

    def test_ai_folder_deleted_as_a_whole_is_cleaned_up(self):
        self.add("_AI_ゴルフ/a.jpg")
        shutil.rmtree(os.path.join(self.root, "_AI_ゴルフ"))
        self.write("x.jpg")
        run_scan(self.db, self.root)
        self.assertEqual(self.registered(), {"x.jpg"})

    def test_photo_deleted_from_normal_folder_is_still_removed(self):
        self.add("sub/a.jpg")
        shutil.rmtree(os.path.join(self.root, "sub"))
        run_scan(self.db, self.root)
        self.assertEqual(self.registered(), set())

    def test_disconnected_drive_does_not_wipe_the_library(self):
        self.add("a.jpg")
        os.rename(self.root, self.root + "_unplugged")
        with self.assertRaises(RuntimeError):
            run_scan(self.db, self.root)
        self.assertEqual(self.registered(), {"a.jpg"})


class TestFoldersRearrangedOutsideTheApp(_LibraryCase):
    """エクスプローラーでフォルダの名前や場所を変えても、同じ写真の記録として引き継ぐこと"""

    def rel(self, fid: int) -> str:
        return os.path.relpath(self.db.get_file_by_id(fid)["path"], self.root).replace(os.sep, "/")

    def embedding_count(self) -> int:
        with self.db.lock:
            return self.db.conn.execute("SELECT COUNT(*) FROM file_embeddings").fetchone()[0]

    def rename(self, old: str, new: str) -> None:
        target = os.path.join(self.root, new)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        os.rename(os.path.join(self.root, old), target)

    def test_renamed_folder_keeps_ids_and_ai_results(self):
        fid = self.add("old name/sub/a.jpg")
        self.rename("old name", "未分類")
        result = run_scan(self.db, self.root)
        self.assertEqual((result["relinked"], result["registered"], result["removed"]), (1, 0, 0))
        self.assertEqual(self.rel(fid), "未分類/sub/a.jpg")
        self.assertEqual(self.embedding_count(), 1)

    def test_single_photo_moved_to_another_folder(self):
        # 元のフォルダは残っているので、走査前の「実在しない記録の整理」で消されやすい
        fid, stays = self.add("a.jpg"), self.add("b.jpg")
        self.rename("a.jpg", "未分類/a.jpg")
        run_scan(self.db, self.root)
        self.assertEqual((self.rel(fid), self.rel(stays)), ("未分類/a.jpg", "b.jpg"))

    def test_ai_folder_moved_while_mode_is_off(self):
        fid = self.add("_AI_ゴルフ/a.jpg")
        self.rename("_AI_ゴルフ", "カテゴリー別/_AI_ゴルフ")
        result = run_scan(self.db, self.root)
        self.assertEqual((result["relinked"], result["removed"]), (1, 0))
        self.assertEqual(self.rel(fid), "カテゴリー別/_AI_ゴルフ/a.jpg")

    def test_classification_can_still_be_undone(self):
        fid = self.add("a.jpg")
        batch = ai_category_service.apply_category_plan(
            self.db, self.root, [{"name": "ゴルフ", "file_ids": [fid]}])["batch_id"]
        self.rename("_AI_ゴルフ", "カテゴリー別/_AI_ゴルフ")
        run_scan(self.db, self.root)
        dest = self.db.get_move_batch_items(batch)[0][2]
        self.assertEqual(os.path.normpath(dest), os.path.normpath(self.db.get_file_by_id(fid)["path"]))
        ai_category_service.undo_move_batch(self.db, batch)
        self.assertEqual(self.rel(fid), "a.jpg")

    def classify_then_lose_the_record(self) -> tuple[str, str]:
        """分類したあと、以前の取り込みの不具合で記録が消え、別の ID で登録し直された状態を作る"""
        fid = self.add("a.jpg")
        batch = ai_category_service.apply_category_plan(
            self.db, self.root, [{"name": "ゴルフ", "file_ids": [fid]}])["batch_id"]
        path = self.db.get_file_by_id(fid)["path"]
        self.add("other.jpg")  # 同じ ID が使い回されないようにする
        self.db.remove_files({path})
        self.db.insert_file(path, os.path.getsize(path), os.path.getmtime(path))
        self.assertNotEqual(self.db.get_file_id_by_path(path), fid)
        return batch, path

    def test_undo_works_after_the_photo_was_registered_again(self):
        batch, path = self.classify_then_lose_the_record()
        new_id = self.db.get_file_id_by_path(path)
        result = ai_category_service.undo_move_batch(self.db, batch)
        self.assertEqual((result["restored"], result["failed_ids"]), (1, []))
        self.assertEqual(self.rel(new_id), "a.jpg")
        self.assertEqual(self.registered(), {"a.jpg", "other.jpg"})

    def test_undo_works_after_registered_again_and_folder_moved(self):
        batch, path = self.classify_then_lose_the_record()
        new_id = self.db.get_file_id_by_path(path)
        self.rename("_AI_ゴルフ", "カテゴリー別/_AI_ゴルフ")
        run_scan(self.db, self.root)
        result = ai_category_service.undo_move_batch(self.db, batch)
        self.assertEqual((result["restored"], result["failed_ids"]), (1, []))
        self.assertEqual(self.rel(new_id), "a.jpg")
        self.assertEqual(self.db.get_move_batch_items(batch), [])

    def test_same_named_photos_follow_their_own_folder(self):
        ids = {}
        for folder in ("x", "y"):
            path = self.write(f"old/{folder}/a.jpg")
            with open(path, "wb") as fp:
                fp.write(b"same size")
            os.utime(path, (1_700_000_000, 1_700_000_000))
            self.db.insert_file(path, os.path.getsize(path), os.path.getmtime(path))
            ids[folder] = self.db.get_file_id_by_path(path)
        self.rename("old", "new")
        run_scan(self.db, self.root)
        self.assertEqual({k: self.rel(v) for k, v in ids.items()}, {"x": "new/x/a.jpg", "y": "new/y/a.jpg"})

    def test_different_photo_with_the_same_name_is_not_mistaken(self):
        fid = self.add("a.jpg")
        os.remove(self.db.get_file_by_id(fid)["path"])
        self.write("another folder/a.jpg")  # 名前だけ同じで、中身（サイズ）が違う
        result = run_scan(self.db, self.root)
        self.assertEqual((result["relinked"], result["registered"]), (0, 1))
        self.assertEqual(self.registered(), {"another folder/a.jpg"})
        self.assertEqual(self.embedding_count(), 0)

    def test_copy_does_not_steal_the_record_of_an_existing_photo(self):
        fid = self.add("a.jpg")
        src = self.db.get_file_by_id(fid)["path"]
        os.makedirs(os.path.join(self.root, "copy"))
        shutil.copy2(src, os.path.join(self.root, "copy", "a.jpg"))
        result = run_scan(self.db, self.root)
        self.assertEqual((result["relinked"], result["registered"]), (0, 1))
        self.assertEqual(self.rel(fid), "a.jpg")


class TestAutomaticImport(_LibraryCase):
    """アプリを開いたときの自動の取り込み。足す・場所を直すだけで、記録は消さない"""

    def auto(self) -> dict:
        return run_scan(self.db, self.root, auto=True)

    def test_adds_new_photos_and_follows_moved_ones(self):
        fid = self.add("a.jpg")
        self.write("_MY_仕事用/new.jpg")
        os.rename(self.db.get_file_by_id(fid)["path"], os.path.join(self.root, "_MY_仕事用", "a.jpg"))
        result = self.auto()
        self.assertEqual((result["registered"], result["relinked"], result["missing"]), (1, 1, 0))
        self.assertEqual(self.registered(), {"_MY_仕事用/a.jpg", "_MY_仕事用/new.jpg"})
        self.assertEqual(self.db.get_file_id_by_path(os.path.join(self.root, "_MY_仕事用", "a.jpg")), fid)

    def test_keeps_records_of_photos_it_cannot_find(self):
        """一時的に外へ出しただけの写真の、AI や顔の記録を、開いただけで失わないこと。"""
        gone = [self.add("trip/a.jpg"), self.add("_AI_ゴルフ/b.jpg")]
        self.add("c.jpg")
        for fid in gone:
            os.remove(self.db.get_file_by_id(fid)["path"])
        result = self.auto()
        self.assertEqual((result["removed"], result["missing"]), (0, 2))
        self.assertEqual(len(self.registered()), 3)
        self.assertEqual(run_scan(self.db, self.root)["missing"], 0)  # ボタンで取り込めば、記録を片付ける
        self.assertEqual(self.registered(), {"c.jpg"})

    def test_video_in_sorted_folder_is_not_dropped(self):
        self.add("_AI_ゴルフ/swing.mp4")
        self.write("a.jpg")
        for auto in (True, False):
            self.assertEqual(run_scan(self.db, self.root, auto=auto)["removed"], 0)
        self.assertIn("_AI_ゴルフ/swing.mp4", self.registered())


class TestModeSetting(_LibraryCase):
    def test_off_by_default_and_remembered(self):
        self.assertFalse(self.db.includes_ai_folders())
        self.db.set_include_ai_folders(True)
        self.assertTrue(self.db.includes_ai_folders())
        self.db.set_include_ai_folders(False)
        self.assertFalse(self.db.includes_ai_folders())


class TestScanScope(_LibraryCase):
    def setUp(self):
        super().setUp()
        self.write("plain.jpg")
        self.write("カテゴリー別/_AI_ゴルフ/g.jpg")
        self.write("カテゴリー別/_AI_ゴルフ/夏の大会/h.jpg")
        self.write("カテゴリー別/_AI_人物・ポートレート/p.jpg")
        self.write("カテゴリー別/_AI_人物_山田/link.jpg")

    def test_sorted_folders_are_imported_but_not_people_folders(self):
        """_AI_ フォルダへ手で入れた写真がライブラリに入らず、整理の対象から漏れていた。"""
        for enabled in (False, True):
            self.db.set_include_ai_folders(enabled)
            run_scan(self.db, self.root)
            self.assertEqual(self.registered(), {
                "plain.jpg", "カテゴリー別/_AI_ゴルフ/g.jpg", "カテゴリー別/_AI_ゴルフ/夏の大会/h.jpg",
                "カテゴリー別/_AI_人物・ポートレート/p.jpg"})
        self.assertEqual(compare_with_disk(self.db, self.root)["disk_count"], 4)

    def test_sorted_photos_are_analyzed_as_samples(self):
        """リセットのあと、仕分け済みの写真が解析されず、行き先を決める見本が 0 枚になっていた。"""
        run_scan(self.db, self.root)
        self.assertEqual(sorted(os.path.basename(r[1]) for r in self.db.get_files_needing_embedding(MODEL)),
                         ["g.jpg", "h.jpg", "p.jpg", "plain.jpg"])
        self.assertEqual(self.db.get_embedding_stats(MODEL)["samples"], 3)

    def test_links_are_not_registered_as_new_photos(self):
        link = os.path.join(self.root, "カテゴリー別", "_AI_ゴルフ", "夏の大会", "h.jpg")
        self.db.record_move_history("b1", [(1, "__LINK__", link, "夏の大会")])
        run_scan(self.db, self.root)
        self.assertNotIn("カテゴリー別/_AI_ゴルフ/夏の大会/h.jpg", self.registered())

    def test_link_in_a_renamed_folder_is_not_registered(self):
        """フォルダの名前を手で変えると、近道の場所が記録と合わなくなる。同じ写真が 2 枚に増えないこと。"""
        photo = os.path.join(self.root, "カテゴリー別", "_AI_ゴルフ", "g.jpg")
        run_scan(self.db, self.root)
        os.makedirs(os.path.join(self.root, "_AI_ゴルフ会"))
        os.link(photo, os.path.join(self.root, "_AI_ゴルフ会", "g.jpg"))
        self.assertEqual(run_scan(self.db, self.root)["registered"], 0)

    def test_count_on_disk_matches_the_library(self):
        """以前に登録済みの写真が近道の一覧にも載っていても、フォルダの枚数とライブラリの枚数がずれない。"""
        run_scan(self.db, self.root)
        link = os.path.join(self.root, "カテゴリー別", "_AI_ゴルフ", "夏の大会", "h.jpg")
        self.db.record_move_history("b1", [(1, "__LINK__", link, "夏の大会")])
        self.assertEqual(compare_with_disk(self.db, self.root)["disk_count"], len(self.registered()))
        self.assertEqual(run_scan(self.db, self.root)["total"], len(self.registered()))

    def test_turning_off_again_keeps_the_records(self):
        self.db.set_include_ai_folders(True)
        run_scan(self.db, self.root)
        self.db.set_include_ai_folders(False)
        self.assertEqual(run_scan(self.db, self.root)["removed"], 0)
        self.assertEqual(len(self.registered()), 4)


class TestReclassification(_LibraryCase):
    """AI で分類したフォルダの中身を、もう一度 AI 分類にかけられること"""

    def setUp(self):
        super().setUp()
        self.meal_in_golf = self.add("_AI_ゴルフ/meal.jpg", axis=1)
        self.golf = self.add("_AI_ゴルフ/g.jpg", axis=0)
        self.golf_event = self.add("_AI_ゴルフ/夏の大会/h.jpg", axis=0)
        self.person = self.add("_AI_人物_山田/p.jpg", axis=0)

    def test_off_ignores_already_sorted_photos(self):
        self.assertEqual(self.discover()["analyzed_count"], 0)
        stats = self.db.get_embedding_stats(MODEL)
        self.assertEqual((stats["samples"], stats["excluded_ai"]), (3, 1))

    def test_on_offers_them_again(self):
        self.db.set_include_ai_folders(True)
        found = {c["name"]: sorted(c["file_ids"]) for c in self.discover()["categories"]}
        self.assertEqual(found, {"ゴルフ": sorted([self.golf, self.golf_event]), "食事・料理": [self.meal_in_golf]})
        stats = self.db.get_embedding_stats(MODEL)
        self.assertEqual((stats["total"], stats["samples"], stats["excluded_ai"]), (3, 0, 1))

    def test_on_offers_photos_without_ai_vectors_for_analysis(self):
        self.db.set_include_ai_folders(True)
        self.db.clear_embeddings()
        ids = {row[0] for row in self.db.get_files_needing_embedding(MODEL)}
        self.assertEqual(ids, {self.meal_in_golf, self.golf, self.golf_event})

    def test_on_ignores_links_to_the_same_photo(self):
        self.db.set_include_ai_folders(True)
        link = self.db.get_file_by_id(self.golf_event)["path"]
        self.db.record_move_history("b1", [(self.golf, "__LINK__", link, "夏の大会")])
        self.assertEqual(self.discover()["analyzed_count"], 2)

    def test_applying_moves_only_misplaced_photos(self):
        self.db.set_include_ai_folders(True)
        plan = [{"name": c["name"], "file_ids": c["file_ids"]} for c in self.discover()["categories"]]
        result = ai_category_service.apply_category_plan(self.db, self.root, plan)

        self.assertEqual((result["moved"], result["already_in_place"], result["failed_ids"]), (1, 2, []))
        rel = {fid: os.path.relpath(self.db.get_file_by_id(fid)["path"], self.root).replace(os.sep, "/")
               for fid in (self.meal_in_golf, self.golf, self.golf_event)}
        self.assertEqual(rel, {
            self.meal_in_golf: "_AI_食事・料理/meal.jpg",
            self.golf: "_AI_ゴルフ/g.jpg",
            # イベントごとに分けたサブフォルダは崩さない
            self.golf_event: "_AI_ゴルフ/夏の大会/h.jpg"})

    def test_undo_back_into_ai_folder_keeps_the_sorted_mark(self):
        result = ai_category_service.apply_category_plan(
            self.db, self.root, [{"name": "食事・料理", "file_ids": [self.meal_in_golf]}])
        ai_category_service.undo_move_batch(self.db, result["batch_id"])
        self.assertEqual(self.db.get_file_by_id(self.meal_in_golf)["status"], "sorted")


class TestLinksAreNotReportedAsDuplicates(_LibraryCase):
    def test_link_and_original(self):
        original, link = self.add("_AI_海/a.jpg"), self.add("_AI_ゴルフ/夏の大会/a.jpg")
        for fid in (original, link):
            self.db.update_analysis_result(fid, "same", "00ff00ff00ff00ff", 50.0)
            with self.db.lock:
                self.db.conn.execute("UPDATE files SET size = 10 WHERE id = ?", (fid,))
        self.assertEqual(len(self.db.get_duplicate_groups()), 1)

        self.db.record_move_history(
            "b1", [(original, "__LINK__", self.db.get_file_by_id(link)["path"], "夏の大会")])
        self.assertEqual(self.db.get_duplicate_groups(), [])
        self.assertEqual([row[0] for row in self.db.get_files_with_phash()], [original])


@unittest.skipUnless(DEPS_AVAILABLE, f"api deps not installed: {IMPORT_ERROR}")
class TestApi(_LibraryCase):
    def setUp(self):
        super().setUp()
        original = state.db
        state.db = self.db
        self.addCleanup(lambda: setattr(state, "db", original))
        self.client = TestClient(app)

    def test_mode_is_switched_from_the_settings_screen(self):
        self.assertIs(self.client.get("/api/settings").json()["include_ai_folders"], False)
        res = self.client.post("/api/settings", json={"include_ai_folders": True})
        self.assertIs(res.json()["include_ai_folders"], True)
        self.assertTrue(self.db.includes_ai_folders())
        # ほかの項目だけを保存しても、モードは変わらない
        trash = os.path.join(self.tmp.name, "trash")
        self.assertIs(self.client.post("/api/settings", json={"trash_folder": trash}).json()["include_ai_folders"], True)

    def test_new_photo_count_is_not_hidden_by_ai_folder_records(self):
        for i in range(3):
            self.add(f"_AI_ゴルフ/{i}.jpg")
        self.add("old.jpg")
        self.write("new.jpg")
        check = self.client.get("/api/scan/check", params={"root_path": self.root}).json()
        self.assertEqual((check["disk_count"], check["new_on_disk"], check["total"]), (5, 1, 4))
        self.assertEqual((check["unsorted"], check["missing_on_disk"]), (1, 0))
        self.assertFalse(check["already_up_to_date"])

    def test_check_tells_that_photos_were_moved_by_hand(self):
        """枚数だけを比べると、手で移した写真（1 枚増えて 1 枚減る）に気づけない。"""
        fid = self.add("a.jpg")
        self.add("_AI_人物_山田/moved.jpg")
        os.makedirs(os.path.join(self.root, "_MY_旅行"))
        os.rename(self.db.get_file_by_id(fid)["path"], os.path.join(self.root, "_MY_旅行", "a.jpg"))
        check = self.client.get("/api/scan/check", params={"root_path": self.root}).json()
        self.assertEqual((check["new_on_disk"], check["missing_on_disk"]), (1, 1))
        self.assertFalse(check["already_up_to_date"])

    def test_automatic_import_passes_the_flag(self):
        with mock.patch.object(state, "start_job") as start_job:
            self.client.post("/api/scan/start", json={"root_path": self.root, "auto": True})
        self.assertIs(start_job.call_args.args[-1], True)


if __name__ == "__main__":
    unittest.main()
