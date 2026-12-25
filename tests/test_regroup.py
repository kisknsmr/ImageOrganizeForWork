"""未分類の写真だけを、条件を変えてまとめ直す処理のテスト。"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

from src.api import state
from src.api_server import app
from src.database import DatabaseManager
from src.services import ai_category_service
from tests.test_ai_category_service import _FakeClipEngine


class TestRegroup(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "library")
        os.makedirs(self.root)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.db.set_setting("root_path", self.root)
        self.rng = np.random.default_rng(7)

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def _add(self, name: str, axis: int, noise: float = 0.01) -> int:
        path = os.path.join(self.root, name)
        with open(path, "wb") as f:
            f.write(b"photo")
        self.db.insert_file(path, 5, 1700000000.0)
        fid = self.db.get_file_id_by_path(path)
        vec = self.rng.normal(0.0, noise, size=512).astype(np.float32)
        vec[axis] += 1.0
        vec /= np.linalg.norm(vec)
        self.db.save_embeddings_batch([(fid, ai_category_service.MODEL_ID, 512, vec.tobytes())])
        return fid

    def test_finds_groups_only_in_the_given_photos(self) -> None:
        cats = [self._add(f"cat_{i}.jpg", 20) for i in range(8)]
        cars = [self._add(f"car_{i}.jpg", 21) for i in range(6)]
        others = [self._add(f"other_{i}.jpg", 22) for i in range(7)]

        res = ai_category_service.regroup_photos(
            self.db, cats + cars, photos_per_group=7, min_similarity=0.8, min_count=5)

        self.assertEqual([sorted(g["file_ids"]) for g in res["categories"]], [cats, cars])
        self.assertTrue(set(others).isdisjoint(i for g in res["categories"] for i in g["file_ids"]))
        self.assertEqual(res["categories"][0]["count"], 8)
        self.assertEqual(res["categories"][0]["source"], "regroup")
        self.assertEqual(res["remaining_count"], 0)

    def test_leaves_out_photos_that_are_not_similar_enough(self) -> None:
        cats = [self._add(f"cat_{i}.jpg", 20) for i in range(12)]
        far = self._add("far.jpg", 21)

        res = ai_category_service.regroup_photos(
            self.db, [*cats, far], photos_per_group=60, min_similarity=0.8, min_count=5)

        self.assertEqual([sorted(g["file_ids"]) for g in res["categories"]], [cats])
        self.assertEqual(res["remaining_count"], 1)

    def test_drops_groups_below_the_minimum_count(self) -> None:
        cats = [self._add(f"cat_{i}.jpg", 20) for i in range(8)]
        few = [self._add(f"few_{i}.jpg", 21) for i in range(3)]
        res = ai_category_service.regroup_photos(
            self.db, cats + few, photos_per_group=5, min_similarity=0.8, min_count=4)
        self.assertEqual(sorted(i for g in res["categories"] for i in g["file_ids"]), cats)
        self.assertEqual(res["remaining_count"], 3)

    def test_handles_one_photo_and_unknown_ids(self) -> None:
        only = self._add("one.jpg", 20)
        self.assertEqual(ai_category_service.regroup_photos(self.db, [only, 999999])["categories"], [])
        self.assertEqual(ai_category_service.regroup_photos(self.db, [999999])["remaining_count"], 0)

    def test_group_ids_are_not_reused_for_other_photos(self) -> None:
        """移したグループの番号を別のグループが受け継ぐと、付けた名前まで移ってしまう。"""
        big = [self._add(f"big_{i}.jpg", 30) for i in range(12)]
        for i in range(8):
            self._add(f"mid_{i}.jpg", 31)
            self._add(f"low_{i}.jpg", 32)

        def clusters() -> dict[str, list[int]]:
            found = ai_category_service.discover_categories(
                self.db, min_score=0.5, min_category_count=5, engine=_FakeClipEngine())  # type: ignore[arg-type]
            return {c["id"]: sorted(c["file_ids"]) for c in found["categories"] if c["source"] == "cluster"}

        before = clusters()
        self.assertIn(big, before.values())
        for fid in big:
            self.db.delete_file_record(fid)
        moved_id = next(k for k, ids in before.items() if ids == big)
        self.assertNotIn(moved_id, clusters())

    def _add_in(self, folder: str, name: str, axis: int) -> int:
        os.makedirs(os.path.join(self.root, folder), exist_ok=True)
        return self._add(os.path.join(folder, name), axis)

    def test_names_do_not_repeat_folders_already_made(self) -> None:
        """前に移したフォルダと同じ名前を出すと、別の写真が 1 つのフォルダに混ざってしまう。"""
        self._add_in("_AI_まとめ直し_03", "old.jpg", 40)
        self._add_in("_AI_未命名グループ_02", "old2.jpg", 41)
        cats = [self._add(f"cat_{i}.jpg", 30) for i in range(12)]
        cats += [self._add(f"car_{i}.jpg", 31) for i in range(8)]

        res = ai_category_service.regroup_photos(self.db, cats, photos_per_group=10, min_count=5)
        self.assertEqual([c["name"] for c in res["categories"]], ["まとめ直し_04", "まとめ直し_05"])
        found = ai_category_service.discover_categories(
            self.db, min_score=0.5, min_category_count=5, engine=_FakeClipEngine())  # type: ignore[arg-type]
        self.assertEqual([c["name"] for c in found["categories"] if c["source"] == "cluster"],
                         ["未命名グループ_03", "未命名グループ_04"])

    def test_returns_a_preview_of_the_photos_left_over(self) -> None:
        cats = [self._add(f"cat_{i}.jpg", 20) for i in range(12)]
        far = self._add("far.jpg", 21)
        res = ai_category_service.regroup_photos(self.db, [*cats, far], photos_per_group=60)
        self.assertEqual([it["id"] for it in res["remaining_items"]], [far])
        self.assertEqual(ai_category_service.regroup_photos(self.db, [far])["remaining_items"][0]["id"], far)

    def test_api_returns_groups_and_checks_the_range(self) -> None:
        cats = [self._add(f"cat_{i}.jpg", 20) for i in range(8)]
        with mock.patch.object(state, "db", self.db):
            client = TestClient(app)
            ok = client.post("/api/ai/categories/regroup", json={"file_ids": cats, "min_count": 5})
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json()["categories"][0]["count"], 8)
            bad = client.post("/api/ai/categories/regroup", json={"file_ids": cats, "min_similarity": 2})
            self.assertEqual(bad.status_code, 422)


if __name__ == "__main__":
    unittest.main()
