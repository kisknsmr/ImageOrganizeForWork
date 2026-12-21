"""
AI 分類確認ビュー & 個別・カテゴリー単位キャンセルサービスの単体テスト。
"""
from __future__ import annotations

import os
import tempfile
import unittest

from PIL import Image

from src.database import DatabaseManager
from src.services import ai_category_service, ai_review_service, cross_event_service


class TestAiReviewService(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "album")
        os.makedirs(self.root, exist_ok=True)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.db.set_setting("root_path", self.root)

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def _create_photo(self, rel_path: str, color: tuple[int, int, int] = (80, 110, 140)) -> int:
        full = os.path.join(self.root, rel_path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        Image.new("RGB", (32, 32), color=color).save(full, format="JPEG")
        st = os.stat(full)
        self.db.insert_file(full, st.st_size, st.st_mtime)
        fid = self.db.get_file_id_by_path(full)
        assert fid is not None
        return fid

    def test_list_folders_and_cancel_single_file_keeps_other_files_in_category(self) -> None:
        f1 = self._create_photo("01 Pictures/golf1.jpg")
        f2 = self._create_photo("01 Pictures/golf2.jpg")
        f3 = self._create_photo("01 Pictures/food1.jpg")
        dest_root = os.path.join(self.root, "カテゴリー別")

        ai_category_service.apply_category_plan(
            self.db,
            destination_root=dest_root,
            categories=[
                {"name": "ゴルフ", "file_ids": [f1, f2]},
                {"name": "食事", "file_ids": [f3]},
            ],
        )

        folders = ai_review_service.list_sorted_folders(self.db)
        self.assertEqual(len(folders), 2)
        golf_folder = next(f for f in folders if f["display_name"] == "ゴルフ")
        self.assertEqual(golf_folder["kind"], "category")
        self.assertEqual(golf_folder["file_count"], 2)
        self.assertEqual(golf_folder["undoable_count"], 2)

        listing = ai_review_service.list_folder_files(self.db, golf_folder["path"])
        self.assertEqual(listing["total"], 2)
        self.assertEqual(listing["undoable_total"], 2)
        f1_item = next(it for it in listing["items"] if it["id"] == f1)
        self.assertTrue(f1_item["can_undo"])
        self.assertFalse(f1_item["is_link"])
        self.assertTrue(f1_item["original_path"].endswith(os.path.join("01 Pictures", "golf1.jpg")))

        # f1 の 1 枚だけ分類をキャンセル
        res = ai_review_service.cancel_file_classifications(self.db, [f1])
        self.assertEqual(res["restored"], 1)
        self.assertEqual(res["unlinked"], 0)
        self.assertEqual(res["failed_ids"], [])
        self.assertEqual(res["removed_dirs"], 0)

        # f1 は元の場所に戻り、f2 と f3 は分類先に残る
        self.assertTrue(os.path.exists(os.path.join(self.root, "01 Pictures", "golf1.jpg")))
        self.assertFalse(os.path.exists(os.path.join(dest_root, "_AI_ゴルフ", "golf1.jpg")))
        self.assertTrue(os.path.exists(os.path.join(dest_root, "_AI_ゴルフ", "golf2.jpg")))
        self.assertTrue(os.path.exists(os.path.join(dest_root, "_AI_食事", "food1.jpg")))

        # 残ったゴルフフォルダを丸ごとキャンセルしても、食事フォルダは残る
        folder_res = ai_review_service.cancel_folder_classification(self.db, golf_folder["path"])
        self.assertEqual(folder_res["restored"], 1)
        self.assertEqual(folder_res["removed_dirs"], 1)
        self.assertFalse(os.path.exists(golf_folder["path"]))
        self.assertTrue(os.path.exists(os.path.join(self.root, "01 Pictures", "golf2.jpg")))
        self.assertTrue(os.path.exists(os.path.join(dest_root, "_AI_食事", "food1.jpg")))

    def test_cancel_hardlink_in_event_subfolder_preserves_original_file(self) -> None:
        g1 = self._create_photo("カテゴリー別/_AI_ゴルフ/g1.jpg")
        g2 = self._create_photo("カテゴリー別/_AI_ゴルフ/g2.jpg")
        lunch = self._create_photo("01 Pictures/lunch.jpg")
        golf_dir = os.path.join(self.root, "カテゴリー別", "_AI_ゴルフ")
        lunch_orig = os.path.join(self.root, "01 Pictures", "lunch.jpg")

        cross_event_service.apply_cross_events(
            self.db,
            golf_dir,
            events=[
                {
                    "name": "2025-05-03_軽井沢ゴルフ",
                    "anchor_file_ids": [g1, g2],
                    "companion_file_ids": [lunch],
                }
            ],
            companion_mode="hardlink",
        )

        folders = ai_review_service.list_sorted_folders(self.db)
        ev_folder = next(f for f in folders if f["kind"] == "event")
        self.assertEqual(ev_folder["file_count"], 3)
        self.assertEqual(ev_folder["link_count"], 1)

        listing = ai_review_service.list_folder_files(self.db, ev_folder["path"])
        link_item = next(it for it in listing["items"] if it["filename"] == "lunch.jpg")
        self.assertTrue(link_item["is_link"])
        self.assertTrue(link_item["can_undo"])
        self.assertIsNotNone(link_item["original_path"])

        # ハードリンク側だけ個別キャンセル → 原本は絶対に残る
        res = ai_review_service.cancel_file_classifications(self.db, [link_item["id"]])
        self.assertEqual(res["unlinked"], 1)
        self.assertEqual(res["restored"], 0)
        self.assertFalse(os.path.exists(os.path.join(ev_folder["path"], "lunch.jpg")))
        self.assertTrue(os.path.exists(lunch_orig))
        self.assertIsNotNone(self.db.get_file_by_id(lunch))

    def test_cancel_file_without_history_falls_back_to_root(self) -> None:
        f_no_hist = self._create_photo("カテゴリー別/_AI_旅行/trip.jpg")
        res = ai_review_service.cancel_file_classifications(self.db, [f_no_hist])
        self.assertEqual(res["moved_fallback"], 1)
        self.assertTrue(os.path.exists(os.path.join(self.root, "trip.jpg")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "カテゴリー別", "_AI_旅行")))


if __name__ == "__main__":
    unittest.main()
