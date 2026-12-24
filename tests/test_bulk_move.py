"""
「まとめて移す」と、移動をまとめて元に戻す仕組みのテスト。

守るべき性質:
  - 移した写真は、1 回の「元に戻す」で全部もとの場所へ戻る（日時イベントまとめも同じ）
  - ライブラリの外やゴミ箱へは移さない
  - 「似た写真」は見本に近い順に並び、見本が足りないときは当て推量をしない
"""
import os
import time
import unittest

from src.services import ai_category_service, bulk_move_service, organize_service
from tests.test_ai_folder_mode import DEPS_AVAILABLE, IMPORT_ERROR, MODEL, _LibraryCase

if DEPS_AVAILABLE:
    from fastapi.testclient import TestClient

    from src.api import state
    from src.api_server import app

DAY = 86400.0
BASE_TS = 1700000000.0


class _BulkCase(_LibraryCase):
    def taken(self, fid: int, day: int) -> int:
        self.db.save_file_exif_batch([(fid, BASE_TS + day * DAY, "exif", None, None)])
        return fid

    def rel(self, fid: int) -> str:
        return os.path.relpath(self.db.get_file_by_id(fid)["path"], self.root).replace(os.sep, "/")

    def folder(self, rel: str) -> str:
        return os.path.normpath(os.path.join(self.root, rel))


class TestPhotosOfAFolder(_BulkCase):
    def test_each_photo_has_day_and_first_home(self):
        moved = self.taken(self.add("ALL/仕事/a.jpg"), 0)
        never_moved = self.taken(self.add("カテゴリー別/_AI_ガジェット/b.jpg"), 3)
        # 2 回分類し直しても、最初にあった場所を「もとのフォルダ」とする
        for name in ("書類", "ガジェット"):
            ai_category_service.apply_category_plan(
                self.db, self.folder("カテゴリー別"), [{"name": name, "file_ids": [moved]}])

        data = bulk_move_service.list_photos(self.db, self.folder("カテゴリー別/_AI_ガジェット"))

        photos = {p["id"]: p for p in data["photos"]}
        self.assertEqual(set(photos), {moved, never_moved})
        self.assertEqual(data["homes"][photos[moved]["home"]].replace(os.sep, "/"), "ALL/仕事")
        self.assertIsNone(photos[never_moved]["home"])
        self.assertEqual(photos[moved]["day"], time.strftime("%Y-%m-%d", time.localtime(BASE_TS)))
        # 新しい日が先
        self.assertEqual([p["id"] for p in data["photos"]], [never_moved, moved])

    def test_photos_in_subfolders_are_not_included(self):
        self.add("_AI_ゴルフ/2026 コンペ/a.jpg")
        top = self.add("_AI_ゴルフ/b.jpg")
        data = bulk_move_service.list_photos(self.db, self.folder("_AI_ゴルフ"))
        self.assertEqual([p["id"] for p in data["photos"]], [top])

    def test_folder_outside_library_is_refused(self):
        with self.assertRaises(ValueError):
            bulk_move_service.list_photos(self.db, self.tmp.name)


class TestDestination(_BulkCase):
    def new(self, name, exclude=True):
        path = bulk_move_service.new_folder_path(self.db, name, exclude_from_ai=exclude)
        return os.path.relpath(path, self.root).replace(os.sep, "/")

    def test_mark_is_added_only_when_chosen(self):
        self.assertEqual(self.new("仕事用"), "カテゴリー別/_MY_仕事用")
        self.assertEqual(self.new("仕事用", exclude=False), "カテゴリー別/仕事用")

    def test_mark_is_not_doubled(self):
        self.assertEqual(self.new("_MY_仕事用"), "カテゴリー別/_MY_仕事用")
        self.assertEqual(self.new("_AI_仕事用"), "カテゴリー別/_MY_仕事用")

    def test_unsafe_names(self):
        self.assertEqual(self.new("a/b\\c:d"), "カテゴリー別/_MY_a_b_c_d")
        for bad in ("", "   ", "_MY_", "..."):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                self.new(bad)

    def test_only_folders_inside_the_library(self):
        self.db.set_trash_folder(self.folder("_TrashBox"))
        ok = self.folder("カテゴリー別/_MY_仕事用")
        self.assertEqual(bulk_move_service.check_destination(self.db, ok), ok)
        for bad in (self.tmp.name, self.root + "2", self.folder("_TrashBox"), self.folder("_TrashBox/x"), ""):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                bulk_move_service.check_destination(self.db, bad)


class TestMoveAndUndo(_BulkCase):
    def test_move_and_undo_in_one_go(self):
        a, b = self.add("_AI_ガジェット/a.jpg"), self.add("other/a.jpg")
        result = bulk_move_service.move_photos(self.db, [a, b, 9999], self.folder("カテゴリー別/_MY_仕事用"))
        self.assertEqual((result["moved"], result["failed_ids"]), (2, [9999]))
        # 同じ名前の写真があっても、上書きしない
        self.assertEqual(len(os.listdir(self.folder("カテゴリー別/_MY_仕事用"))), 2)
        self.assertEqual({self.rel(a).rsplit("/", 1)[0], self.rel(b).rsplit("/", 1)[0]}, {"カテゴリー別/_MY_仕事用"})

        undone = ai_category_service.undo_move_batch(self.db, result["batch_id"])
        self.assertEqual(undone["restored"], 2)
        self.assertEqual((self.rel(a), self.rel(b)), ("_AI_ガジェット/a.jpg", "other/a.jpg"))
        self.assertFalse(os.path.exists(self.folder("カテゴリー別/_MY_仕事用")))

    def test_photos_already_there_are_left_alone(self):
        a = self.add("_MY_仕事用/a.jpg")
        result = bulk_move_service.move_photos(self.db, [a], self.folder("_MY_仕事用"))
        self.assertEqual((result["moved"], result["already_in_place"], result["batch_id"]), (0, 1, None))

    def test_photos_in_a_subfolder_move_up_to_the_parent(self):
        """自分で選んだ行き先なので、子フォルダの写真も親フォルダの直下へ出す"""
        inside, there = self.add("旅行/京都/a.jpg"), self.add("旅行/b.jpg")
        result = bulk_move_service.move_photos(self.db, [inside, there], self.folder("旅行"))
        self.assertEqual((result["moved"], result["already_in_place"]), (1, 1))
        self.assertEqual((self.rel(inside), self.rel(there)), ("旅行/a.jpg", "旅行/b.jpg"))
        ai_category_service.undo_move_batch(self.db, result["batch_id"])
        self.assertEqual((self.rel(inside), self.rel(there)), ("旅行/京都/a.jpg", "旅行/b.jpg"))

    def test_message_does_not_promise_undo_when_nothing_moved(self):
        a = self.add("_MY_仕事用/a.jpg")
        said = []
        bulk_move_service.move_photos(self.db, [a], self.folder("_MY_仕事用"), status_cb=said.append)
        self.assertNotIn("元に戻せます", said[-1])
        self.assertIn("1 件", said[-1])

    def test_stop_in_the_middle_can_be_undone(self):
        ids = [self.add(f"x/{i}.jpg") for i in range(4)]
        done = []
        result = bulk_move_service.move_photos(
            self.db, ids, self.folder("_MY_仕事用"),
            progress_cb=lambda n, _t: done.append(n), should_stop=lambda: bool(done) and done[-1] >= 2)
        self.assertTrue(result["stopped"])
        self.assertEqual(result["moved"], 2)
        ai_category_service.undo_move_batch(self.db, result["batch_id"])
        self.assertEqual({self.rel(i) for i in ids}, {f"x/{i}.jpg" for i in range(4)})

    def test_moves_before_a_crash_can_still_be_undone(self):
        """移動の途中でアプリが落ちても、そこまでの分は元に戻せる"""
        ids = [self.add(f"x/{i}.jpg") for i in range(3)]

        def crash(done, _total):
            if done == 2:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            bulk_move_service.move_photos(self.db, ids, self.folder("_MY_仕事用"), progress_cb=crash)
        batch = self.db.get_recent_move_batches(limit=1)[0]
        self.assertEqual(batch["count"], 2)
        ai_category_service.undo_move_batch(self.db, batch["batch_id"])
        self.assertEqual({self.rel(i) for i in ids}, {f"x/{i}.jpg" for i in range(3)})

    def test_date_events_can_be_undone(self):
        a, b, c = self.add("x/a.jpg"), self.add("y/b.jpg"), self.add("y/c.jpg")
        result = organize_service.apply_groups(
            self.db, self.folder("イベント別"),
            [{"name": "2026-11-29", "file_ids": [a, b]}, {"name": "2026-11-30", "file_ids": [c]}])
        self.assertEqual(result["moved"], 3)
        self.assertEqual(self.rel(b), "イベント別/2026-11-29/b.jpg")
        batches = self.db.get_recent_move_batches()
        self.assertEqual([(x["batch_id"], x["count"]) for x in batches], [(result["batch_id"], 3)])
        ai_category_service.undo_move_batch(self.db, result["batch_id"])
        self.assertEqual([self.rel(i) for i in (a, b, c)], ["x/a.jpg", "y/b.jpg", "y/c.jpg"])
        self.assertFalse(os.path.exists(self.folder("イベント別/2026-11-29")))


class TestSimilarToSamples(_BulkCase):
    """axis が同じ写真は同じ見た目、という作り物の特徴で確かめる"""

    def library(self):
        src = "_AI_ガジェット"
        work = [self.taken(self.add(f"{src}/w{i}.jpg", axis=0), i) for i in range(12)]
        toys = [self.taken(self.add(f"{src}/t{i}.jpg", axis=1), 20 + i) for i in range(12)]
        return self.folder(src), work, toys

    def test_similar_photos_come_first_and_samples_are_left_out(self):
        folder, work, toys = self.library()
        result = bulk_move_service.find_similar(self.db, folder, sample_ids=work[:6])
        self.assertTrue(result["ready"])
        self.assertEqual(set(result["scores"]), set(work[6:]))
        self.assertEqual(result["sample_count"], 6)

    def test_photos_already_in_the_destination_are_samples_too(self):
        folder, work, toys = self.library()
        dest = self.folder("_MY_仕事用")
        for i in range(6):
            self.taken(self.add(f"_MY_仕事用/m{i}.jpg", axis=0), 40 + i)
        result = bulk_move_service.find_similar(self.db, folder, sample_ids=[], destination=dest)
        self.assertEqual(result["sample_count"], 6)
        self.assertEqual(set(result["scores"]), set(work))

    def test_too_few_samples(self):
        folder, work, _toys = self.library()
        result = bulk_move_service.find_similar(self.db, folder, sample_ids=work[:2])
        self.assertEqual((result["ready"], result["scores"]), (False, {}))

    def test_photos_without_ai_data_are_skipped(self):
        folder, work, _toys = self.library()
        with self.db.lock:
            self.db.conn.execute("DELETE FROM file_embeddings WHERE file_id = ? AND model_name = ?", (work[7], MODEL))
            self.db.conn.commit()
        result = bulk_move_service.find_similar(self.db, folder, sample_ids=work[:6])
        self.assertEqual(set(result["scores"]), set(work[6:]) - {work[7]})


@unittest.skipUnless(DEPS_AVAILABLE, IMPORT_ERROR)
class TestBulkMoveApi(_BulkCase):
    def setUp(self):
        super().setUp()
        original = state.db
        state.db = self.db
        self.addCleanup(setattr, state, "db", original)
        self.client = TestClient(app)

    def wait(self):
        for _ in range(200):
            job = self.client.get("/api/scan/status").json()
            if not job["running"]:
                return job
            time.sleep(0.02)
        self.fail("job did not finish")

    def test_choose_move_and_undo(self):
        a, b = self.add("_AI_ガジェット/a.jpg"), self.add("_AI_ガジェット/b.jpg")
        folders = self.client.get("/api/bulk-move/folders").json()
        self.assertEqual([(f["theme_label"], f["file_count"]) for f in folders["folders"]], [("ガジェット", 2)])
        photos = self.client.get("/api/bulk-move/photos", params={"folder": folders["folders"][0]["path"]}).json()
        self.assertEqual(len(photos["photos"]), 2)

        res = self.client.post("/api/bulk-move/start", json={
            "file_ids": [a], "new_folder": "仕事用", "exclude_from_ai": True})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["destination"], self.folder("カテゴリー別/_MY_仕事用"))
        job = self.wait()
        self.assertEqual((job["kind"], job["result"]["moved"]), ("bulk_move", 1))
        self.assertEqual(self.rel(a), "カテゴリー別/_MY_仕事用/a.jpg")

        # 2 回目からは、できたフォルダを選んで移す
        self.client.post("/api/bulk-move/start", json={"file_ids": [b], "destination": res.json()["destination"]})
        self.wait()
        self.assertEqual(self.rel(b), "カテゴリー別/_MY_仕事用/b.jpg")
        self.client.post(f"/api/ai/moves/{job['result']['batch_id']}/undo/start")
        self.wait()
        self.assertEqual(self.rel(a), "_AI_ガジェット/a.jpg")

    def test_bad_requests(self):
        a = self.add("x/a.jpg")
        for body in (
            {"file_ids": [a]},
            {"file_ids": [a], "new_folder": " "},
            {"file_ids": [a], "destination": self.tmp.name},
            {"file_ids": [], "new_folder": "仕事用"},
        ):
            with self.subTest(body=body):
                self.assertIn(self.client.post("/api/bulk-move/start", json=body).status_code, (400, 422))
        self.assertEqual(self.client.get("/api/bulk-move/photos", params={"folder": "Z:\\none"}).status_code, 400)
        self.assertEqual(self.rel(a), "x/a.jpg")


if __name__ == "__main__":
    unittest.main()
