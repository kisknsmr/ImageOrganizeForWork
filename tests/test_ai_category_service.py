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
        from src.services.scan_analyze_service import count_disk_files, run_scan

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

        # 2. 次回ディスク走査（count_disk_files / run_scan）も _AI_ゴルフ を自動除外する
        self.assertEqual(count_disk_files(self.root), 1)
        run_scan(self.db, self.root)
        self.assertEqual(self.db.get_file_count(), 1)

        # 3. 前処理（01 Pictures / 02 Movies / 03 Others 振り分け）も _AI_ゴルフ を触らない
        targets, _already = scan_folder(self.root, full=True)
        self.assertEqual(len(targets), 1)
        self.assertTrue(targets[0][0].endswith("meal_0.jpg"))

        # 4. 再スキャン後でも Undo で _AI_ゴルフ から元フォルダへ復元＆再登録できる
        undone = ai_category_service.undo_move_batch(self.db, applied["batch_id"])
        self.assertEqual(undone["restored"], 5)
        self.assertFalse(os.path.exists(os.path.join(self.root, "_AI_ゴルフ")))
        self.assertEqual(count_disk_files(self.root), 6)


if __name__ == "__main__":
    unittest.main()
