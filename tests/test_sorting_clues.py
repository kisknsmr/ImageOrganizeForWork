"""自動分類の手がかり（撮影日時・場所・分けたフォルダ・よく行く場所）のテスト。"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime
from typing import Optional
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

from src.api import state
from src.api_server import app
from src.database import DatabaseManager
from src.services import ai_category_service
from src.services.ai_category_service.area_names import area_names
from src.services.ai_category_service.context import build_context
from tests.test_ai_category_service import _FakeClipEngine

MATSUMOTO = (36.2387, 137.9690)
KOCHI = (33.5607, 133.5315)
HOUR = 3600.0


def at(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


class CluesTestCase(unittest.TestCase):
    """写真を、見た目（向き）・撮影日時・場所を決めて置ける土台"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "library")
        os.makedirs(self.root)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.db.set_setting("root_path", self.root)
        self.rng = np.random.default_rng(3)
        self.count = 0

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def add(
        self,
        folder: str,
        axis: int,
        taken: Optional[float] = None,
        place: Optional[tuple[float, float]] = None,
        noise: float = 0.012,
        source: str = "exif",
    ) -> int:
        self.count += 1
        path = os.path.join(self.root, folder, f"p{self.count:04d}.jpg")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"photo")
        self.db.insert_file(path, 5, 1700000000.0)
        fid = self.db.get_file_id_by_path(path)
        vec = self.rng.normal(0.0, noise, size=512).astype(np.float32)
        vec[450 + axis] += 1.0  # 試験用の辞書は 449 までの向きを使う
        vec /= np.linalg.norm(vec)
        self.db.save_embeddings_batch([(fid, ai_category_service.MODEL_ID, 512, vec.tobytes())])
        if taken is not None:
            lat, lon = place or (None, None)
            self.db.save_file_exif_batch([(fid, taken, source, lat, lon)])
        return fid

    def add_many(self, count: int, folder: str, axis: int, start: Optional[float] = None, **kw) -> list[int]:
        return [self.add(folder, axis, None if start is None else start + i * 60, **kw) for i in range(count)]

    def discover(self, **options) -> dict:
        return ai_category_service.discover_categories(
            self.db, min_score=0.5, engine=_FakeClipEngine(), **options)  # type: ignore[arg-type]

    @staticmethod
    def of(result: dict, source: str) -> list[dict]:
        return [cat for cat in result["categories"] if cat["source"] == source]


class TestContext(CluesTestCase):
    def context_of(self, *ids: int):
        photos = self.db.load_sorting_photos(ai_category_service.MODEL_ID)
        order = [photo.id for photo in photos]
        return build_context(photos), [order.index(fid) for fid in ids]

    def test_photos_more_than_four_hours_apart_are_different_events(self) -> None:
        start = at("2024-05-03 09:00")
        a, b, c = self.add("x", 1, start), self.add("x", 1, start + 3 * HOUR), self.add("x", 1, start + 8 * HOUR)
        context, (ia, ib, ic) = self.context_of(a, b, c)
        self.assertEqual(context.event[ia], context.event[ib])
        self.assertNotEqual(context.event[ib], context.event[ic])

    def test_a_photo_without_location_borrows_it_from_a_photo_taken_near_in_time(self) -> None:
        start = at("2024-05-03 09:00")
        near, far = self.add("x", 1, start + 1 * HOUR), self.add("x", 1, start + 3 * HOUR)
        own = self.add("x", 1, start, place=MATSUMOTO)
        context, (i_near, i_far, i_own) = self.context_of(near, far, own)
        self.assertAlmostEqual(context.lat[i_near], MATSUMOTO[0], places=4)
        self.assertTrue(context.borrowed[i_near])
        self.assertFalse(context.borrowed[i_own])
        self.assertTrue(np.isnan(context.lat[i_far]))

    def test_file_date_is_not_used_as_the_time_taken(self) -> None:
        """コピーした日などに変わるので、ファイルの日付しか無い写真を同じ出来事とみなさない。"""
        start = at("2024-05-03 09:00")
        a, b = self.add("x", 1, start, source="mtime"), self.add("x", 1, start, source="mtime")
        self.add("x", 1, start, place=MATSUMOTO)
        context, (ia, ib, _) = self.context_of(a, b, a)
        self.assertNotEqual(context.event[ia], context.event[ib])
        self.assertTrue(np.isnan(context.lat[ia]))

    def test_zero_zero_is_not_a_location(self) -> None:
        a = self.add("x", 1, at("2024-05-03 09:00"), place=(0.0, 0.0))
        context, (ia,) = self.context_of(a)
        self.assertTrue(np.isnan(context.lat[ia]))


class TestFinerGroups(CluesTestCase):
    def test_finds_more_than_eight_groups(self) -> None:
        for axis in range(12):
            self.add_many(12, "x", axis)
        groups = self.of(self.discover(photos_per_group=12), "cluster")
        self.assertEqual([g["count"] for g in groups], [12] * 12)

    def test_smaller_groups_when_asked_for_finer_ones(self) -> None:
        for axis in range(4):
            for sub in range(4):
                start = at(f"2024-0{sub + 1}-0{axis + 1} 10:00")
                self.add_many(10, "x", axis, start)
        coarse = self.of(self.discover(photos_per_group=60), "cluster")
        fine = self.of(self.discover(photos_per_group=10), "cluster")
        self.assertLess(len(coarse), len(fine))

    def test_photos_that_look_the_same_are_split_by_event(self) -> None:
        spring = self.add_many(10, "x", 0, at("2024-03-01 10:00"), noise=0.02)
        autumn = self.add_many(10, "x", 0, at("2024-10-01 10:00"), noise=0.02)
        groups = self.of(self.discover(photos_per_group=10), "cluster")
        self.assertEqual(sorted(sorted(g["file_ids"]) for g in groups), sorted([spring, autumn]))

    def test_a_few_photos_of_different_things_are_not_mixed(self) -> None:
        """枚数が少ないと 1 組にまとめられ、違う種類が混ざって消えることがあった。"""
        kinds = [self.add_many(8, "x", axis) for axis in range(3)]
        groups = self.of(self.discover(photos_per_group=60), "cluster")
        self.assertEqual(sorted(sorted(g["file_ids"]) for g in groups), kinds)

    def test_regroup_also_uses_events(self) -> None:
        spring = self.add_many(10, "x", 0, at("2024-03-01 10:00"), noise=0.02)
        autumn = self.add_many(10, "x", 0, at("2024-10-01 10:00"), noise=0.02)
        found = ai_category_service.regroup_photos(self.db, spring + autumn, photos_per_group=10)
        self.assertEqual(sorted(sorted(g["file_ids"]) for g in found["categories"]), sorted([spring, autumn]))


class TestGroupNames(CluesTestCase):
    def test_named_after_the_day_and_the_town(self) -> None:
        self.add_many(8, "Camera", 0, at("2024-05-03 10:00"), place=MATSUMOTO)
        (group,) = self.of(self.discover(), "cluster")
        self.assertEqual(group["name"], "2024-05-03_松本市")
        self.assertIn("松本市", group["clues"])

    def test_named_after_the_original_folder(self) -> None:
        self.add_many(8, os.path.join("album", "水族館"), 0, at("2024-05-03 10:00"), place=MATSUMOTO)
        (group,) = self.of(self.discover(), "cluster")
        self.assertEqual(group["name"], "2024-05-03_水族館")

    def test_no_clue_keeps_the_plain_name(self) -> None:
        self.add_many(8, "Camera", 0)
        (group,) = self.of(self.discover(), "cluster")
        self.assertEqual(group["name"], "未命名グループ_01")
        self.assertEqual(group["clues"], "")

    def test_a_group_from_many_days_says_when_and_what_it_looks_like(self) -> None:
        for month in range(1, 9):
            self.add("Camera", 0, at(f"202{month % 2 + 2}-0{month}-03 10:00"))
        with mock.patch.object(ai_category_service.discovery, "_theme_clue", return_value="「食事」に近い"):
            (group,) = self.of(self.discover(), "cluster")
        self.assertEqual(group["name"], "未命名グループ_01")
        self.assertEqual(group["clues"], "「食事」に近い ・ 2022〜2023年")

    def test_two_groups_never_share_a_name_and_existing_folders_are_avoided(self) -> None:
        """同じ名前の候補を続けて移すと、別のまとまりが 1 つのフォルダに混ざってしまう。"""
        day = at("2024-05-03 10:00")
        self.add_many(8, os.path.join("カテゴリー別", "_AI_2024-05-03_松本市"), 40, day, place=MATSUMOTO)
        self.add_many(8, "Camera", 0, day, place=MATSUMOTO)
        self.add_many(8, "Camera", 1, day, place=MATSUMOTO)
        names = sorted(g["name"] for g in self.of(self.discover(photos_per_group=8), "cluster"))
        self.assertEqual(names, ["2024-05-03_松本市_2", "2024-05-03_松本市_3"])


class TestLearnFromFolders(CluesTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.site = os.path.join("カテゴリー別", "_MY_現場")
        self.meal = os.path.join("カテゴリー別", "_AI_食事")
        for month in range(1, 7):
            self.add_many(8, self.site, 20, at(f"2023-0{month}-05 10:00"), place=KOCHI, noise=0.03)
            self.add_many(8, self.meal, 21, at(f"2023-0{month}-15 19:00"), place=MATSUMOTO, noise=0.03)

    def test_suggests_the_folder_that_looks_the_same(self) -> None:
        new = self.add_many(5, "Camera", 20, at("2024-01-01 10:00"), noise=0.03)
        (group,) = self.of(self.discover(), "folder")
        self.assertEqual(sorted(group["file_ids"]), new)
        self.assertEqual(group["folder"], os.path.join(self.root, self.site))
        self.assertEqual(group["name"], "現場")
        self.assertGreaterEqual(group["avg_score"], 0.8)

    def test_photos_unlike_any_folder_are_left_alone(self) -> None:
        self.add_many(12, "Camera", 30, at("2024-01-01 10:00"), noise=0.03)
        self.assertEqual(self.of(self.discover(), "folder"), [])

    def test_can_be_turned_off(self) -> None:
        self.add_many(5, "Camera", 20, at("2024-01-01 10:00"))
        self.assertEqual(self.of(self.discover(learn_folders=False), "folder"), [])

    def test_people_folders_are_not_examples(self) -> None:
        """人物フォルダは同じ写真への近道なので、見本にしない。"""
        for month in range(1, 7):
            self.add_many(8, os.path.join("人物別", "_AI_人物_A"), 22, at(f"2023-0{month}-25 10:00"))
        self.add_many(8, "Camera", 22, at("2024-01-01 10:00"))
        self.assertEqual(self.of(self.discover(), "folder"), [])

    def test_one_folder_alone_is_not_enough(self) -> None:
        with mock.patch.object(ai_category_service.discovery, "MIN_FOLDER_SAMPLES", 49):
            self.add_many(2, self.site, 20, at("2023-07-05 10:00"))
            self.add_many(5, "Camera", 20, at("2024-01-01 10:00"))
            self.assertEqual(self.of(self.discover(), "folder"), [])


class TestNamedPlaces(CluesTestCase):
    def test_photos_taken_at_a_named_place_become_a_candidate(self) -> None:
        self.db.save_named_place("自宅", *KOCHI)
        near = (KOCHI[0] + 0.001, KOCHI[1])
        here = [self.add("Camera", i, at(f"2024-01-0{i + 1} 10:00"), place=near) for i in range(5)]
        borrowed = self.add("Camera", 10, at("2024-01-01 11:00"))
        self.add("Camera", 11, at("2024-01-08 10:00"), place=(KOCHI[0] + 0.02, KOCHI[1]))
        (group,) = self.of(self.discover(), "place")
        self.assertEqual(group["name"], "自宅")
        self.assertEqual(sorted(group["file_ids"]), sorted([*here, borrowed]))
        self.assertIn("1 枚", group["clues"])

    def test_two_places_with_one_name_are_one_candidate(self) -> None:
        self.db.save_named_place("会社", *KOCHI)
        self.db.save_named_place("会社", *MATSUMOTO)
        a = self.add("Camera", 0, at("2024-01-01 10:00"), place=KOCHI)
        b = self.add("Camera", 1, at("2024-02-01 10:00"), place=MATSUMOTO)
        (group,) = self.of(self.discover(), "place")
        self.assertEqual(sorted(group["file_ids"]), [a, b])

    def test_a_place_named_after_a_folder_goes_into_that_folder(self) -> None:
        folder = os.path.join("カテゴリー別", "_MY_仕事用")
        self.add_many(3, folder, 40)
        self.db.save_named_place("仕事用", *KOCHI)
        self.add("Camera", 0, at("2024-01-01 10:00"), place=KOCHI)
        (group,) = self.of(self.discover(), "place")
        self.assertEqual(group["folder"], os.path.join(self.root, folder))

    def test_lists_places_visited_often_with_the_name_of_the_town(self) -> None:
        for day in range(1, 7):
            self.add("Camera", 0, at(f"2024-01-0{day} 10:00"), place=KOCHI)
        self.add_many(20, "Camera", 1, at("2024-02-01 10:00"), place=MATSUMOTO)
        (place,) = ai_category_service.list_places(self.db)["places"]
        self.assertEqual((place["days"], place["count"], place["area"]), (6, 6, "高知市"))
        self.assertIsNone(place["name"])
        self.assertEqual(place["unsorted_count"], 6)

    def test_a_named_place_stays_in_the_list_with_its_name(self) -> None:
        for day in range(1, 7):
            self.add("Camera", 0, at(f"2024-01-0{day} 10:00"), place=KOCHI)
        self.db.save_named_place("自宅", *KOCHI)
        self.db.save_named_place("実家", *MATSUMOTO)
        places = ai_category_service.list_places(self.db)["places"]
        self.assertEqual([(p["name"], p["days"]) for p in places], [("自宅", 6), ("実家", 0)])


class TestAreaNames(unittest.TestCase):
    def test_town_names_without_the_internet(self) -> None:
        with mock.patch("socket.socket", side_effect=AssertionError("外へつないではいけない")):
            names = area_names(np.array([KOCHI[0], MATSUMOTO[0], 59.9139]), np.array([KOCHI[1], MATSUMOTO[1], 10.7522]))
        self.assertEqual(names, ["高知市", "松本市", "オスロ"])

    def test_no_name_in_the_middle_of_the_ocean_or_without_a_location(self) -> None:
        self.assertEqual(area_names(np.array([0.0, np.nan]), np.array([-150.0, np.nan])), [None, None])


class TestCluesApi(CluesTestCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(state, "db", self.db)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(app)

    def test_name_rename_and_forget_a_place(self) -> None:
        for day in range(1, 7):
            self.add("Camera", 0, at(f"2024-01-0{day} 10:00"), place=KOCHI)
        place = self.client.get("/api/ai/places").json()["places"][0]
        saved = self.client.post(
            "/api/ai/places", json={"name": " 自宅 ", "lat": place["lat"], "lon": place["lon"]}).json()
        self.assertEqual(saved["name"], "自宅")
        place = self.client.get("/api/ai/places").json()["places"][0]
        self.assertEqual((place["name"], place["id"]), ("自宅", saved["id"]))

        renamed = {"id": saved["id"], "name": "家", "lat": place["lat"], "lon": place["lon"]}
        self.assertEqual(self.client.post("/api/ai/places", json=renamed).json()["id"], saved["id"])
        self.assertEqual([p["name"] for p in self.client.get("/api/ai/places").json()["places"]], ["家"])

        self.client.delete(f"/api/ai/places/{saved['id']}")
        self.assertIsNone(self.client.get("/api/ai/places").json()["places"][0]["name"])

    def test_a_place_needs_a_name(self) -> None:
        res = self.client.post("/api/ai/places", json={"name": "  ", "lat": 35.0, "lon": 139.0})
        self.assertEqual(res.status_code, 400)

    def test_moves_into_the_existing_folder_and_back(self) -> None:
        folder = os.path.join(self.root, "カテゴリー別", "_MY_現場")
        self.add_many(2, os.path.join("カテゴリー別", "_MY_現場"), 20)
        fid = self.add("Camera", 20)
        before = self.db.get_file_by_id(fid)["path"]
        root = os.path.join(self.root, "カテゴリー別")
        moved = self.client.post("/api/ai/categories/apply", json={
            "destination_root": root, "categories": [{"name": "現場", "file_ids": [fid], "folder": folder}]}).json()
        self.assertEqual(os.path.dirname(self.db.get_file_by_id(fid)["path"]), folder)
        self.assertFalse(os.path.exists(os.path.join(root, "_AI_現場")))
        self.client.post(f"/api/ai/moves/{moved['batch_id']}/undo")
        self.assertEqual(self.db.get_file_by_id(fid)["path"], before)
        self.assertTrue(os.path.isfile(before))

    def test_refuses_a_folder_outside_the_library_or_missing(self) -> None:
        fid = self.add("Camera", 20)
        outside = os.path.join(self.tmp.name, "outside")
        os.makedirs(outside)
        for folder in (outside, os.path.join(self.root, "_AI_無い")):
            for url in ("/api/ai/categories/apply", "/api/ai/categories/apply/start"):
                res = self.client.post(url, json={
                    "destination_root": self.root,
                    "categories": [{"name": "x", "file_ids": [fid], "folder": folder}]})
                self.assertEqual(res.status_code, 400, (folder, url))
        self.assertTrue(os.path.isfile(self.db.get_file_by_id(fid)["path"]))


if __name__ == "__main__":
    unittest.main()
