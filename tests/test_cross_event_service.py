"""
Phase 3 分類後フォルダ深掘り × 時間・場所クロス分類サービスの単体テスト。
"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime

from PIL import Image

from src.database import DatabaseManager
from src.services import ai_category_service, cross_event_service


class TestCrossEventService(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "album")
        os.makedirs(self.root, exist_ok=True)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.db.set_setting("root_path", self.root)

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def _create_photo(
        self,
        rel_path: str,
        dt_str: str,
        lat: float | None = None,
        lon: float | None = None,
    ) -> int:
        full = os.path.join(self.root, rel_path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        Image.new("RGB", (32, 32), color=(90, 140, 80)).save(full, format="JPEG")
        ts = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S").timestamp()
        os.utime(full, (ts, ts))
        st = os.stat(full)
        self.db.insert_file(full, st.st_size, ts)
        fid = self.db.get_file_id_by_path(full)
        assert fid is not None
        self.db.save_file_exif_batch([(fid, ts, "exif", lat, lon)])
        return fid

    def test_cross_events_splits_rounds_pulls_nearby_companions_and_filters_far_gps(self) -> None:
        # Day 1: 軽井沢ゴルフ（3枚）＋ 昼食（同日同エリア・_AI_食事・料理）＋ 鹿（未整理・同日）
        #        ＋ 自宅の夜ごはん（60km遠方 → GPS距離フィルタで除外されるべき）
        g1 = self._create_photo("カテゴリー別/_AI_ゴルフ/g1.jpg", "2025-05-03 08:10:00", 36.330, 138.630)
        g2 = self._create_photo("カテゴリー別/_AI_ゴルフ/g2.jpg", "2025-05-03 10:30:00", 36.331, 138.631)
        g3 = self._create_photo("カテゴリー別/_AI_ゴルフ/g3.jpg", "2025-05-03 14:15:00", 36.330, 138.632)
        lunch = self._create_photo("カテゴリー別/_AI_食事・料理/lunch.jpg", "2025-05-03 12:00:00", 36.332, 138.630)
        deer = self._create_photo("01 Pictures/deer.jpg", "2025-05-03 13:10:00", None, None)
        far_dinner = self._create_photo("カテゴリー別/_AI_食事・料理/tokyo.jpg", "2025-05-03 15:45:00", 35.680, 139.760)

        # Day 2: 箱根ゴルフ（2枚）
        h1 = self._create_photo("カテゴリー別/_AI_ゴルフ/h1.jpg", "2025-06-14 09:00:00", 35.232, 139.106)
        h2 = self._create_photo("カテゴリー別/_AI_ゴルフ/h2.jpg", "2025-06-14 11:30:00", 35.232, 139.106)

        # キャッシュ済み地名をセット（軽井沢72ゴルフには「ゴルフ」が含まれるので重複付与されない）
        self.db.save_cached_geocode("36.330", "138.631", "軽井沢72ゴルフ")
        self.db.save_cached_geocode("35.232", "139.106", "箱根町")

        golf_dir = os.path.join(self.root, "カテゴリー別", "_AI_ゴルフ")
        preview = cross_event_service.build_cross_events(
            self.db,
            golf_dir,
            gap_hours=4.0,
            window_hours=2.0,
            max_distance_km=5.0,
            min_anchor_count=2,
            pull_from_ai_folders=True,
        )

        self.assertEqual(len(preview["events"]), 2)
        # 新しい順: Day 2 → Day 1
        ev_jun = preview["events"][0]
        ev_may = preview["events"][1]

        self.assertEqual(ev_jun["suggested_name"], "2025-06-14_箱根町_ゴルフ")
        self.assertEqual(set(ev_jun["anchor_file_ids"]), {h1, h2})
        self.assertEqual(ev_jun["companion_count"], 0)

        self.assertEqual(ev_may["suggested_name"], "2025-05-03_軽井沢72ゴルフ")
        self.assertEqual(set(ev_may["anchor_file_ids"]), {g1, g2, g3})
        # lunch と deer が引き寄せられ、遠方(tokyo)は除外される
        self.assertEqual(set(ev_may["companion_file_ids"]), {lunch, deer})
        self.assertNotIn(far_dinner, ev_may["companion_file_ids"])

    def test_apply_hardlink_and_undo_preserves_companion_originals(self) -> None:
        g1 = self._create_photo("カテゴリー別/_AI_ゴルフ/g1.jpg", "2025-05-03 08:10:00")
        g2 = self._create_photo("カテゴリー別/_AI_ゴルフ/g2.jpg", "2025-05-03 10:10:00")
        lunch = self._create_photo("カテゴリー別/_AI_食事・料理/lunch.jpg", "2025-05-03 12:00:00")

        golf_dir = os.path.join(self.root, "カテゴリー別", "_AI_ゴルフ")
        lunch_orig = os.path.join(self.root, "カテゴリー別", "_AI_食事・料理", "lunch.jpg")

        applied = cross_event_service.apply_cross_events(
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
        self.assertEqual(applied["moved_anchors"], 2)
        self.assertEqual(applied["companion_linked"], 1)
        self.assertIsNotNone(applied["batch_id"])

        ev_dir = os.path.join(golf_dir, "2025-05-03_軽井沢ゴルフ")
        self.assertTrue(os.path.exists(os.path.join(ev_dir, "g1.jpg")))
        self.assertTrue(os.path.exists(os.path.join(ev_dir, "g2.jpg")))
        self.assertTrue(os.path.exists(os.path.join(ev_dir, "lunch.jpg")))
        # 食事フォルダの原本も残っており、同じ実体（ハードリンク）である
        self.assertTrue(os.path.exists(lunch_orig))
        self.assertTrue(os.path.samefile(lunch_orig, os.path.join(ev_dir, "lunch.jpg")))

        # Undo: ゴルフ本体は _AI_ゴルフ 直下へ戻り、lunch のリンクだけ削除（原本は無傷）
        undone = ai_category_service.undo_move_batch(self.db, applied["batch_id"])
        self.assertEqual(undone["restored"], 3)
        self.assertFalse(os.path.exists(ev_dir))
        self.assertTrue(os.path.exists(os.path.join(golf_dir, "g1.jpg")))
        self.assertTrue(os.path.exists(os.path.join(golf_dir, "g2.jpg")))
        self.assertTrue(os.path.exists(lunch_orig))

    def test_explorer_folder_rename_auto_relinks_preserving_file_id(self) -> None:
        fid = self._create_photo("カテゴリー別/_AI_ゴルフ/g1.jpg", "2025-05-03 08:10:00")
        old_dir = os.path.join(self.root, "カテゴリー別", "_AI_ゴルフ")
        new_dir = os.path.join(self.root, "カテゴリー別", "_AI_マイゴルフ")
        os.rename(old_dir, new_dir)

        sync = self.db.sync_folder_files_with_relink(new_dir)
        self.assertEqual(sync["relinked"], 1)
        self.assertEqual(sync["inserted"], 0)
        row = self.db.get_file_by_id(fid)
        assert row is not None
        self.assertEqual(os.path.normpath(row["path"]), os.path.normpath(os.path.join(new_dir, "g1.jpg")))

    def test_list_cross_folders_includes_nested_ai_and_unclassified_folders(self) -> None:
        self._create_photo("01 Pictures/_AI_ゴルフ/g1.jpg", "2025-05-03 08:10:00")
        self._create_photo("01 Pictures/_AI_ゴルフ/2025-05-03_済/done.jpg", "2025-05-03 09:00:00")
        self._create_photo("01 Pictures/未分類イベント/u1.jpg", "2025-05-03 10:00:00")
        self._create_photo("01 Pictures/未分類イベント/u2.jpg", "2025-05-03 10:30:00")
        # 人物フォルダは対象外
        self._create_photo("カテゴリー別/_AI_人物_太郎/p1.jpg", "2025-05-03 11:00:00")

        folders = cross_event_service.list_cross_folders(self.db, include_videos=False)
        ai_folders = [f for f in folders if f.get("is_ai_folder")]
        reg_folders = [f for f in folders if not f.get("is_ai_folder")]

        self.assertEqual(len(ai_folders), 1)
        self.assertEqual(ai_folders[0]["theme_label"], "ゴルフ")
        self.assertEqual(ai_folders[0]["sub_event_count"], 1)
        self.assertTrue(any(f["theme_label"] == "未分類イベント" and f["file_count"] == 2 for f in reg_folders))
        self.assertFalse(any("_AI_人物_" in f["name"] for f in folders))

    def test_build_cross_events_pulls_unclassified_with_on_demand_exif_and_pull_source(self) -> None:
        # アンカー 2 枚（ゴルフ）
        self._create_photo("カテゴリー別/_AI_ゴルフ/g1.jpg", "2025-05-03 08:10:00")
        self._create_photo("カテゴリー別/_AI_ゴルフ/g2.jpg", "2025-05-03 10:10:00")
        # 他 _AI_ フォルダの候補（EXIF あり）
        lunch_ai = self._create_photo("カテゴリー別/_AI_食事/lunch.jpg", "2025-05-03 09:30:00")

        # AI 未分類の画像（file_exif 未登録 & 13桁 Unix ms ファイル名・mtime は別日時）
        target_ts = datetime.strptime("2025-05-03 09:45:00", "%Y-%m-%d %H:%M:%S").timestamp()
        unix_ms_name = f"{int(target_ts * 1000)}.jpg"
        unsorted_path = os.path.join(self.root, "01 Pictures", unix_ms_name)
        os.makedirs(os.path.dirname(unsorted_path), exist_ok=True)
        Image.new("RGB", (32, 32), color=(120, 90, 60)).save(unsorted_path, format="JPEG")
        # mtime をわざと全く別の日時にして、ファイル名/EXIF オンデマンド解析が効くことを検証
        fake_mtime = datetime.strptime("2026-01-01 00:00:00", "%Y-%m-%d %H:%M:%S").timestamp()
        os.utime(unsorted_path, (fake_mtime, fake_mtime))
        self.db.insert_file(unsorted_path, os.path.getsize(unsorted_path), fake_mtime)
        unsorted_id = self.db.get_file_id_by_path(unsorted_path)
        assert unsorted_id is not None

        golf_dir = os.path.join(self.root, "カテゴリー別", "_AI_ゴルフ")

        # pull_source="all" → 未分類 + 他 _AI_ の両方が引き寄せられる
        res_all = cross_event_service.build_cross_events(self.db, golf_dir, pull_source="all")
        self.assertEqual(len(res_all["events"]), 1)
        self.assertEqual(set(res_all["events"][0]["companion_file_ids"]), {lunch_ai, unsorted_id})

        # pull_source="unsorted" → AI 未分類のみ
        res_unsorted = cross_event_service.build_cross_events(self.db, golf_dir, pull_source="unsorted")
        self.assertEqual(set(res_unsorted["events"][0]["companion_file_ids"]), {unsorted_id})

        # pull_source="ai_only" → 他 _AI_ フォルダのみ
        res_ai = cross_event_service.build_cross_events(self.db, golf_dir, pull_source="ai_only")
        self.assertEqual(set(res_ai["events"][0]["companion_file_ids"]), {lunch_ai})


if __name__ == "__main__":
    unittest.main()
