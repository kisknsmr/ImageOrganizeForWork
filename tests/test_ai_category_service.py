"""
Phase 1 AI 自動カテゴリー発見・移動・Undo サービスの単体テスト。
実モデルをダウンロードせず、決定的なダミー CLIP エンコーダで全ロジックを高速検証する。
"""
from __future__ import annotations

import os
import tempfile
import unittest

import numpy as np

from src.database import DatabaseManager
from src.services import ai_category_service


class _FakeClipEngine:
    """テスト用の決定的な 512 次元エンコーダ。"""

    def __init__(self) -> None:
        self.active_accelerator = "CPU (Fake)"

    def ensure_loaded(self, status_cb=None) -> None:
        pass

    @staticmethod
    def _basis(idx: int) -> np.ndarray:
        v = np.zeros(512, dtype=np.float32)
        v[idx % 512] = 1.0
        return v

    def encode_images(self, batch_nchw: np.ndarray) -> np.ndarray:
        out = np.zeros((batch_nchw.shape[0], 512), dtype=np.float32)
        out[:, 0] = 1.0
        return out

    def encode_texts(self, prompts: list[str]) -> np.ndarray:
        out = []
        for p in prompts:
            low = p.lower()
            if "golf" in low or "ゴルフ" in low:
                out.append(self._basis(0))
            elif "food" in low or "meal" in low or "izakaya" in low or "食事" in low:
                out.append(self._basis(1))
            elif "screenshot" in low:
                out.append(self._basis(2))
            elif "camping" in low or "キャンプ" in low:
                out.append(self._basis(3))
            else:
                # 他の辞書項目は別軸へ逃がす
                out.append(self._basis(50 + (abs(hash(low)) % 400)))
        return np.stack(out, axis=0)


class TestAiCategoryService(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "library")
        os.makedirs(self.root, exist_ok=True)
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.db = DatabaseManager(self.db_path)
        self.db.set_setting("root_path", self.root)
        self.engine = _FakeClipEngine()

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def _add_file_with_vec(self, rel_name: str, axis: int, strength: float = 1.0) -> int:
        full = os.path.join(self.root, rel_name)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(b"fake-jpg-bytes")
        self.db.insert_file(full, 14, 1700000000.0)
        fid = self.db.get_file_id_by_path(full)
        vec = np.zeros(512, dtype=np.float32)
        vec[axis] = strength
        if strength < 1.0:
            vec[499] = float(np.sqrt(max(0.0, 1.0 - strength * strength)))
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        self.db.save_embeddings_batch([(fid, ai_category_service.MODEL_ID, 512, vec.tobytes())])
        return fid

    def test_auto_discovers_frequent_categories_and_ignores_sparse(self) -> None:
        # ゴルフ 6 枚・食事 5 枚・スクショ 2 枚（min_category_count=5 なのでゴルフと食事だけ自動フォルダ化）
        for i in range(6):
            self._add_file_with_vec(f"golf_{i}.jpg", axis=0)
        for i in range(5):
            self._add_file_with_vec(f"meal_{i}.jpg", axis=1)
        for i in range(2):
            self._add_file_with_vec(f"shot_{i}.png", axis=2)

        res = ai_category_service.discover_categories(
            self.db,
            min_score=0.22,
            min_category_count=5,
            include_unknown_clusters=False,
            engine=self.engine,  # type: ignore[arg-type]
        )
        names = [c["name"] for c in res["categories"]]
        self.assertEqual(names, ["ゴルフ", "食事・料理"])
        self.assertEqual(res["categories"][0]["count"], 6)
        self.assertEqual(res["categories"][1]["count"], 5)
        self.assertEqual(res["unclassified_count"], 2)

    def test_custom_concept_surfaces_immediately(self) -> None:
        for i in range(3):
            self._add_file_with_vec(f"camp_{i}.jpg", axis=3)

        self.db.upsert_custom_category("キャンプ", "camping tent outdoors")
        res = ai_category_service.discover_categories(
            self.db,
            min_score=0.22,
            min_category_count=5,
            include_unknown_clusters=False,
            engine=self.engine,  # type: ignore[arg-type]
        )
        by_name = {c["name"]: c for c in res["categories"]}
        self.assertIn("キャンプ", by_name)
        self.assertEqual(by_name["キャンプ"]["source"], "custom")
        self.assertEqual(by_name["キャンプ"]["count"], 3)

    def test_apply_directly_under_category_and_undo_restores_all(self) -> None:
        ids = [self._add_file_with_vec(f"sub/golf_{i}.jpg", axis=0) for i in range(4)]
        dest_root = os.path.join(self.tmp.name, "sorted")
        os.makedirs(dest_root, exist_ok=True)

        applied = ai_category_service.apply_category_plan(
            self.db,
            destination_root=dest_root,
            categories=[{"name": "ゴルフ", "file_ids": ids}],
        )
        self.assertEqual(applied["moved"], 4)
        self.assertEqual(applied["failed_ids"], [])
        self.assertIsNotNone(applied["batch_id"])

        golf_dir = os.path.join(dest_root, "_AI_ゴルフ")
        self.assertTrue(os.path.isdir(golf_dir))
        self.assertEqual(len(os.listdir(golf_dir)), 4)

        # Undo で元の sub/ へ完全復元され、空になった _AI_ゴルフ/ も片付く
        undone = ai_category_service.undo_move_batch(self.db, applied["batch_id"])
        self.assertEqual(undone["restored"], 4)
        self.assertEqual(undone["failed_ids"], [])
        self.assertFalse(os.path.exists(golf_dir))
        for i in range(4):
            self.assertTrue(os.path.exists(os.path.join(self.root, f"sub/golf_{i}.jpg")))

    def test_ai_prefixed_folders_excluded_from_scan_preprocess_and_discovery(self) -> None:
        from src.services.preprocess_service import scan_folder
        from src.services.scan_analyze_service import compare_with_disk, run_scan

        ids = [self._add_file_with_vec(f"raw/golf_{i}.jpg", axis=0) for i in range(5)]
        self._add_file_with_vec("raw/meal_0.jpg", axis=1)

        # ライブラリ直下に _AI_ゴルフ として移動（既に _AI_ が付いていても二重付与されない）
        applied = ai_category_service.apply_category_plan(
            self.db,
            destination_root=self.root,
            categories=[{"name": "_AI_ゴルフ", "file_ids": ids}],
        )
        self.assertEqual(applied["moved"], 5)
        self.assertTrue(os.path.isdir(os.path.join(self.root, "_AI_ゴルフ")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "_AI__AI_ゴルフ")))

        # 1. AI 埋め込み統計 & 再発見から _AI_ゴルフ 内の 5 件が自動除外される
        stats = self.db.get_embedding_stats(ai_category_service.MODEL_ID)
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["excluded_ai"], 5)
        disc = ai_category_service.discover_categories(
            self.db, min_score=0.22, min_category_count=1, include_unknown_clusters=False,
            engine=self.engine,  # type: ignore[arg-type]
        )
        self.assertEqual(disc["analyzed_count"], 1)
        self.assertEqual([c["name"] for c in disc["categories"]], ["食事・料理"])

        # 2. 次回ディスク走査（compare_with_disk / run_scan）は _AI_ゴルフ の中も見るが、
        #    登録済みなので増えも減りもしない（消すと AI・顔の解析が失われる）
        self.assertEqual(compare_with_disk(self.db, self.root)["disk_count"], 6)
        res = run_scan(self.db, self.root)
        self.assertEqual((res["registered"], res["removed"]), (0, 0))
        self.assertEqual(self.db.get_file_count(), 6)

        # 3. 前処理（01 Pictures / 02 Movies / 03 Others 振り分け）も _AI_ゴルフ を触らない
        targets, _already = scan_folder(self.root, full=True)
        self.assertEqual(len(targets), 1)
        self.assertTrue(targets[0][0].endswith("meal_0.jpg"))

        # 4. 再スキャン後でも Undo で _AI_ゴルフ から元フォルダへ復元＆再登録できる
        undone = ai_category_service.undo_move_batch(self.db, applied["batch_id"])
        self.assertEqual(undone["restored"], 5)
        self.assertFalse(os.path.exists(os.path.join(self.root, "_AI_ゴルフ")))
        self.assertEqual(compare_with_disk(self.db, self.root)["disk_count"], 6)

    def test_unreadable_and_missing_files_recorded_as_skipped_without_retry_loop(self) -> None:
        from PIL import Image

        # 正常な JPEG 1 件 + 壊れた偽 JPEG 1 件 + ディスク不在 1 件
        ok_path = os.path.join(self.root, "valid.jpg")
        Image.new("RGB", (64, 64), color=(120, 180, 90)).save(ok_path, format="JPEG")
        corrupt_path = os.path.join(self.root, "corrupt.jpg")
        with open(corrupt_path, "wb") as f:
            f.write(b"not-a-real-jpeg-cache")
        missing_path = os.path.join(self.root, "gone.jpg")

        self.db.insert_file(ok_path, os.path.getsize(ok_path), 1700000000.0)
        self.db.insert_file(corrupt_path, os.path.getsize(corrupt_path), 1700000000.0)
        self.db.insert_file(missing_path, 123, 1700000000.0)

        res1 = ai_category_service.run_embedding_job(
            self.db, engine=self.engine  # type: ignore[arg-type]
        )
        self.assertEqual(res1["embedded"], 1)
        self.assertEqual(res1["skipped"], 2)

        stats = self.db.get_embedding_stats(ai_category_service.MODEL_ID)
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["embedded"], 1)
        self.assertEqual(stats["skipped"], 2)
        self.assertEqual(stats["pending"], 0)

        # load_embeddings_raw は dim=0 のスキップ行を除外する
        loaded = self.db.load_embeddings_raw(ai_category_service.MODEL_ID)
        self.assertEqual(len(loaded), 1)
        self.assertTrue(loaded[0][1].endswith("valid.jpg"))

        # 再実行してもスキップ済みを再試行しない
        res2 = ai_category_service.run_embedding_job(
            self.db, engine=self.engine  # type: ignore[arg-type]
        )
        self.assertEqual(res2["embedded"], 0)
        self.assertEqual(res2["skipped"], 0)

    def test_apply_category_plan_reports_progress_and_supports_cancel_with_undo(self) -> None:
        ids = [self._add_file_with_vec(f"raw/golf_{i}.jpg", axis=0) for i in range(5)]
        dest_root = os.path.join(self.tmp.name, "sorted_cancel")
        os.makedirs(dest_root, exist_ok=True)

        progress_events: list[tuple[int, int]] = []
        status_messages: list[str] = []
        moved_so_far = 0

        def on_progress(cur: int, total: int) -> None:
            nonlocal moved_so_far
            moved_so_far = cur
            progress_events.append((cur, total))

        applied = ai_category_service.apply_category_plan(
            self.db,
            destination_root=dest_root,
            categories=[{"name": "ゴルフ", "file_ids": ids}],
            status_cb=status_messages.append,
            progress_cb=on_progress,
            should_stop=lambda: moved_so_far >= 2,
        )
        self.assertTrue(applied["stopped"])
        self.assertEqual(applied["moved"], 2)
        self.assertIsNotNone(applied["batch_id"])
        self.assertTrue(any(cur == 2 and total == 5 for cur, total in progress_events))
        self.assertTrue(any("中止" in msg for msg in status_messages))

        # 中止した途中移動分も Undo で完全に元へ戻せる
        undone = ai_category_service.undo_move_batch(self.db, applied["batch_id"])
        self.assertEqual(undone["restored"], 2)
        for i in range(5):
            self.assertTrue(os.path.exists(os.path.join(self.root, f"raw/golf_{i}.jpg")))

    def test_videos_excluded_by_default_and_optional_include_videos(self) -> None:
        from src.services.face_service import FACE_MODEL_ID
        from src.services.scan_analyze_service import compare_with_disk, run_scan

        img_path = os.path.join(self.root, "photo.jpg")
        vid_path = os.path.join(self.root, "clip.mp4")
        with open(img_path, "wb") as f:
            f.write(b"fake-jpg")
        with open(vid_path, "wb") as f:
            f.write(b"fake-mp4")

        # 既定(include_videos=False)は写真のみカウント・スキャン
        self.assertEqual(compare_with_disk(self.db, self.root)["disk_count"], 1)
        self.assertEqual(compare_with_disk(self.db, self.root, include_videos=True)["disk_count"], 2)
        run_scan(self.db, self.root)
        self.assertEqual(self.db.get_file_count(), 1)

        # include_videos=True で動画も DB に入った状態でも、AI・顔スキャンの既定は写真のみ
        run_scan(self.db, self.root, include_videos=True)
        self.assertEqual(self.db.get_file_count(), 2)

        ai_stats_default = self.db.get_embedding_stats(ai_category_service.MODEL_ID)
        self.assertEqual(ai_stats_default["total"], 1)
        self.assertEqual(ai_stats_default["excluded_videos"], 1)

        ai_stats_with_vid = self.db.get_embedding_stats(
            ai_category_service.MODEL_ID, include_videos=True
        )
        self.assertEqual(ai_stats_with_vid["total"], 2)
        self.assertEqual(ai_stats_with_vid["excluded_videos"], 0)

        face_stats_default = self.db.get_face_scan_stats(FACE_MODEL_ID)
        self.assertEqual(face_stats_default["total"], 1)
        self.assertEqual(face_stats_default["excluded_videos"], 1)

        face_stats_with_vid = self.db.get_face_scan_stats(FACE_MODEL_ID, include_videos=True)
        self.assertEqual(face_stats_with_vid["total"], 2)
        self.assertEqual(face_stats_with_vid["excluded_videos"], 0)

    def test_incremental_scan_picks_up_new_photo_preserving_existing_embeddings(self) -> None:
        from src.services.scan_analyze_service import run_scan

        # 既存写真 2 枚（AI 解析済み）
        self._add_file_with_vec("old_1.jpg", axis=0)
        self._add_file_with_vec("old_2.jpg", axis=1)
        stats_before = self.db.get_embedding_stats(ai_category_service.MODEL_ID)
        self.assertEqual(stats_before["embedded"], 2)
        self.assertEqual(stats_before["pending"], 0)

        # 新しい写真を 1 枚追加して差分スキャン
        new_path = os.path.join(self.root, "brand_new.jpg")
        with open(new_path, "wb") as f:
            f.write(b"new-photo-bytes")

        res = run_scan(self.db, self.root)
        self.assertEqual(res["registered"], 1)
        self.assertEqual(res["removed"], 0)

        # 既存の 2 枚の埋め込みは保持され、新規 1 枚だけ pending になる
        stats_after = self.db.get_embedding_stats(ai_category_service.MODEL_ID)
        self.assertEqual(stats_after["total"], 3)
        self.assertEqual(stats_after["embedded"], 2)
        self.assertEqual(stats_after["pending"], 1)

    def test_apply_does_not_pollute_custom_concepts_and_legacy_ai_prefix_ignored(self) -> None:
        ids = [self._add_file_with_vec(f"raw/golf_{i}.jpg", axis=0) for i in range(3)]
        dest_root = os.path.join(self.tmp.name, "sorted_clean")
        os.makedirs(dest_root, exist_ok=True)

        applied = ai_category_service.apply_category_plan(
            self.db,
            destination_root=dest_root,
            categories=[{"name": "ゴルフ", "file_ids": ids}],
        )
        self.assertEqual(applied["moved"], 3)
        # 移動実行で custom_categories に _AI_ゴルフ が自動混入されないこと
        self.assertEqual(self.db.get_all_custom_categories(), [])

        # 万一 DB に過去の _AI_* 残骸（プロンプト無し）が残っていても候補に出ないこと
        self.db.record_custom_category("_AI_人物・ポートレート")
        self._add_file_with_vec("raw/meal_1.jpg", axis=1)
        res = ai_category_service.discover_categories(
            self.db,
            min_score=0.22,
            min_category_count=1,
            include_unknown_clusters=False,
            engine=self.engine,  # type: ignore[arg-type]
        )
        concept_names = [c["name"] for c in res["available_concepts"]]
        self.assertNotIn("_AI_人物・ポートレート", concept_names)


if __name__ == "__main__":
    unittest.main()
