"""「フォルダ別に整理」: フォルダを選んで、その中の写真だけを見て、残す・捨てるを決める。"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from fastapi.testclient import TestClient

    from src.api import state
    from src.api_server import app
    from src.database import DatabaseManager
    DEPS_AVAILABLE = True
    IMPORT_ERROR = ""
except ImportError as exc:
    DEPS_AVAILABLE = False
    IMPORT_ERROR = str(exc)


@unittest.skipUnless(DEPS_AVAILABLE, f"api deps not installed: {IMPORT_ERROR}")
class TestBrowse(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "lib")
        self.db = DatabaseManager(os.path.join(self.tmp, "t.db"))
        original = state.db
        state.db = self.db

        def cleanup():
            state.db = original
            self.db.close()
            shutil.rmtree(self.tmp, ignore_errors=True)

        self.addCleanup(cleanup)
        self.client = TestClient(app)
        self.db.set_setting("root_path", self.root)
        self.golf1 = self.add("分類/_AI_ゴルフ/b.jpg", mtime=300)
        self.golf2 = self.add("分類/_AI_ゴルフ/夏/a.jpg", mtime=100)
        self.golf3 = self.add("分類/_AI_ゴルフ/c.jpg", mtime=200)
        self.club = self.add("分類/_AI_ゴルフ場/d.jpg", mtime=50)
        self.top = self.add("e.jpg", mtime=10)

    def add(self, rel: str, mtime: float) -> int:
        path = os.path.normpath(os.path.join(self.root, rel))
        self.db.insert_file(path, 10, mtime)
        return self.db.get_file_id_by_path(path)

    def folder(self, rel: str = "") -> str:
        return os.path.normpath(os.path.join(self.root, rel))

    def photos(self, rel: str = "", **params) -> dict:
        res = self.client.get("/api/browse/photos", params={"folder": self.folder(rel), **params})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    # --- 写真の一覧 ---
    def test_only_the_chosen_folder_and_below_in_date_order(self):
        """名前の先頭が同じだけの、となりのフォルダ（_AI_ゴルフ場）は混ざらない。"""
        page = self.photos("分類/_AI_ゴルフ")
        self.assertEqual(page["ids"], [self.golf2, self.golf3, self.golf1])
        self.assertEqual([item["id"] for item in page["items"]], page["ids"])

    def test_taken_date_wins_over_file_date(self):
        self.db.save_file_exif_batch([(self.golf1, 5.0, "exif", None, None)])
        page = self.photos("分類/_AI_ゴルフ")
        self.assertEqual(page["ids"], [self.golf1, self.golf2, self.golf3])
        self.assertEqual(page["items"][0]["taken_at"], 5.0)

    def test_pages_cut_the_items_but_not_the_ids(self):
        page = self.photos("分類/_AI_ゴルフ", page=2, limit=2)
        self.assertEqual([item["id"] for item in page["items"]], [self.golf1])
        self.assertEqual((page["total"], len(page["ids"])), (3, 3))

    def test_filter_by_judgement_and_count_each(self):
        self.db.update_triage_status(self.golf1, "discard")
        self.db.update_triage_status(self.golf2, "keep")
        page = self.photos("分類/_AI_ゴルフ", state="none")
        self.assertEqual(page["ids"], [self.golf3])
        self.assertEqual(page["counts"], {"all": 3, "none": 1, "keep": 1, "discard": 1, "skip": 0})
        self.assertEqual(self.photos("分類/_AI_ゴルフ", state="discard")["ids"], [self.golf1])

    def test_search_looks_through_the_whole_folder(self):
        self.assertEqual(self.photos(search="ゴルフ", limit=1)["total"], 4)
        self.assertEqual(self.photos(search="A.JPG")["ids"], [self.golf2])

    def test_search_does_not_match_the_place_of_the_library(self):
        """対象フォルダより上の名前まで調べると、全部の写真が当たってしまう。"""
        self.assertEqual(self.photos(search=os.path.basename(self.root))["total"], 0)

    def test_trash_is_not_listed(self):
        with self.db.lock:
            self.db.conn.execute("UPDATE files SET status = 'trash' WHERE id = ?", (self.golf1,))
        self.assertEqual(self.photos("分類/_AI_ゴルフ")["counts"]["all"], 2)

    def test_folder_outside_the_library_is_refused(self):
        res = self.client.get("/api/browse/photos", params={"folder": self.tmp})
        self.assertEqual(res.status_code, 400)

    # --- フォルダの一覧 ---
    def test_folders_tell_how_many_are_left(self):
        self.db.update_triage_status(self.golf1, "keep")
        res = self.client.get("/api/browse/folders").json()
        self.assertEqual(res["root_path"], self.root)
        counts = {os.path.relpath(f["path"], self.root).replace(os.sep, "/"): (f["total"], f["remaining"])
                  for f in res["folders"]}
        self.assertEqual(counts, {
            ".": (1, 1), "分類/_AI_ゴルフ": (2, 1), "分類/_AI_ゴルフ/夏": (1, 1), "分類/_AI_ゴルフ場": (1, 1)})

    # --- まとめて決める ---
    def judge(self, items: list[tuple[int, str | None]]) -> dict:
        return self.client.post("/api/files/batch-triage", json={
            "items": [{"id": fid, "action": action} for fid, action in items]}).json()

    def test_judging_many_can_be_undone_with_the_answer(self):
        self.db.update_triage_status(self.golf1, "skip")
        res = self.judge([(self.golf1, "keep"), (self.golf2, "keep")])
        self.assertEqual(res["updated"], 2)
        self.assertEqual(self.photos("分類/_AI_ゴルフ")["counts"]["keep"], 2)

        self.judge([(item["id"], item["action"]) for item in res["previous"]])
        self.assertEqual(self.photos("分類/_AI_ゴルフ")["counts"],
                         {"all": 3, "none": 2, "keep": 0, "discard": 0, "skip": 1})

    def test_unknown_photos_are_not_counted(self):
        res = self.judge([(self.golf1, "keep"), (999999, "keep")])
        self.assertEqual((res["updated"], [p["id"] for p in res["previous"]]), (1, [self.golf1]))


if __name__ == "__main__":
    unittest.main()
