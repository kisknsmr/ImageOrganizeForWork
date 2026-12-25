"""人物の統合（フォルダへの反映・元に戻す・「同じ人かも？」・再グルーピングでも残ること）のテスト。"""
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
from src.services import face_service


def _vector(axis: int, lean: tuple[int, float] | None = None, seed: int = 0) -> bytes:
    """axis の向きの顔。lean=(別の向き, 強さ) を渡すと、その人に少し似た顔になる。"""
    v = np.random.default_rng(seed * 1000 + axis).normal(0.0, 0.01, size=128).astype(np.float32)
    v[axis] += 1.0
    if lean:
        v[lean[0]] += lean[1]
    return (v / np.linalg.norm(v)).tobytes()


class PeopleTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "library")
        self.out = os.path.join(self.root, "カテゴリー別")
        os.makedirs(self.root)
        self.db = DatabaseManager(os.path.join(self.tmp.name, "test.db"))
        self.db.set_setting("root_path", self.root)
        self.seed = 0

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def photo(self, rel: str, *faces: bytes) -> int:
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"photo " + rel.encode("utf-8"))
        self.db.insert_file(path, os.path.getsize(path), 1700000000.0)
        fid = self.db.get_file_id_by_path(path)
        self.db.save_face_scan_batch(
            face_service.FACE_MODEL_ID, [(fid, len(faces))],
            [(fid, 0.1 + 0.4 * i, 0.2, 0.3, 0.3, 0.9, face) for i, face in enumerate(faces)])
        return fid

    def photos(self, prefix: str, axis: int, count: int, lean: tuple[int, float] | None = None) -> list[int]:
        self.seed += 1
        return [self.photo(f"{prefix}_{i}.jpg", _vector(axis, lean, self.seed * 100 + i)) for i in range(count)]

    def cluster(self) -> dict:
        return face_service.cluster_faces(self.db, similarity_threshold=0.42, min_faces=2)

    def person_of(self, fid: int) -> dict:
        for person in self.db.list_people_summary(include_ignored=True):
            if fid in person["file_ids"] or fid in person["foldered_file_ids"]:
                return person
        raise AssertionError(f"photo {fid} has no person")

    def export(self, *people: dict, mode: str = "hardlink") -> dict:
        return face_service.export_people_folders(
            self.db, self.out,
            [{"id": p["id"], "name": p["name"], "file_ids": p["file_ids"]} for p in people], mode=mode)

    def folder(self, name: str) -> list[str]:
        path = os.path.join(self.out, f"_AI_人物_{name}")
        return sorted(os.listdir(path)) if os.path.isdir(path) else []

    def named(self, fid: int, name: str) -> dict:
        self.db.rename_person(self.person_of(fid)["id"], name)
        return self.person_of(fid)


class TestMergeSurvivesRegrouping(PeopleTestCase):
    def test_merged_unnamed_people_stay_together(self) -> None:
        a, b = self.photos("a", 0, 5), self.photos("b", 1, 4)
        self.cluster()
        face_service.merge_people(self.db, self.person_of(a[0])["id"], [self.person_of(b[0])["id"]])
        self.assertTrue(self.person_of(a[0])["kept"])
        self.cluster()
        self.assertEqual(sorted(self.person_of(a[0])["file_ids"]), sorted(a + b))

    def test_new_photos_join_either_side_of_a_merged_person(self) -> None:
        a, b = self.photos("a", 0, 12), self.photos("b", 1, 3)
        self.cluster()
        face_service.merge_people(self.db, self.person_of(a[0])["id"], [self.person_of(b[0])["id"]])
        new = self.photos("late", 1, 1)
        self.cluster()
        self.assertEqual(self.person_of(new[0])["id"], self.person_of(a[0])["id"])

    def test_new_groups_do_not_take_the_name_of_a_kept_person(self) -> None:
        a, b = self.photos("a", 0, 5), self.photos("b", 1, 4)
        self.photos("c", 2, 9)
        self.cluster()
        face_service.merge_people(self.db, self.person_of(a[0])["id"], [self.person_of(b[0])["id"]])
        self.photos("d", 3, 10)
        self.cluster()
        names = [p["name"] for p in self.db.list_people_summary()]
        self.assertEqual(len(names), 3)
        self.assertEqual(len(set(names)), 3)

    def test_moved_person_keeps_the_card_and_receives_new_photos(self) -> None:
        a = self.photos("a", 0, 4)
        self.cluster()
        self.export(self.named(a[0], "太郎"), mode="move")
        self.cluster()
        person = self.person_of(a[0])
        self.assertEqual((person["photo_count"], sorted(person["foldered_file_ids"])), (0, a))
        self.assertIsNotNone(person["representative_face_id"])
        self.assertTrue(person["has_folder"])
        self.assertEqual(len(person["items"]), 4)

        new = self.photos("new", 0, 2)
        self.cluster()
        self.assertEqual(self.person_of(new[0])["name"], "太郎")
        self.assertEqual(sorted(self.person_of(new[0])["file_ids"]), new)


class TestUndoMerge(PeopleTestCase):
    def test_undo_brings_back_the_people_as_they_were(self) -> None:
        a, b, c = self.photos("a", 0, 5), self.photos("b", 1, 4), self.photos("c", 2, 3)
        self.cluster()
        self.named(b[0], "花子")
        before = self.db.list_people_summary()
        res = face_service.merge_people(
            self.db, self.person_of(a[0])["id"], [self.person_of(b[0])["id"], self.person_of(c[0])["id"]])
        self.assertEqual(res["merged_faces"], 7)
        self.assertEqual(len(self.db.list_people_summary()), 1)

        merges = self.db.list_people_merges()
        self.assertEqual([(m["id"], m["can_undo"]) for m in merges], [(res["merge_id"], True)])
        self.assertIn("花子", merges[0]["source_names"])
        face_service.undo_people_merge(self.db, res["merge_id"])
        self.assertEqual(self.db.list_people_summary(), before)
        self.assertEqual(self.db.list_people_merges(), [])

    def test_undo_waits_for_the_later_merge(self) -> None:
        a, b, c = self.photos("a", 0, 5), self.photos("b", 1, 4), self.photos("c", 2, 3)
        self.cluster()
        pa, pb, pc = (self.person_of(x[0])["id"] for x in (a, b, c))
        first = face_service.merge_people(self.db, pb, [pc])["merge_id"]
        second = face_service.merge_people(self.db, pa, [pb])["merge_id"]
        self.assertEqual({m["id"]: m["can_undo"] for m in self.db.list_people_merges()}, {first: False, second: True})
        with self.assertRaises(ValueError):
            face_service.undo_people_merge(self.db, first)
        face_service.undo_people_merge(self.db, second)
        face_service.undo_people_merge(self.db, first)
        self.assertEqual(sorted(p["photo_count"] for p in self.db.list_people_summary()), [3, 4, 5])

    def test_undo_does_not_reuse_a_name_taken_in_the_meantime(self) -> None:
        a, b = self.photos("a", 0, 5), self.photos("b", 1, 4)
        self.cluster()
        res = face_service.merge_people(self.db, self.person_of(a[0])["id"], [self.person_of(b[0])["id"]])
        self.photos("c", 2, 6)
        self.cluster()
        face_service.undo_people_merge(self.db, res["merge_id"])
        names = [p["name"] for p in self.db.list_people_summary()]
        self.assertEqual(len(names), 3)
        self.assertEqual(len(set(names)), 3)

    def test_unknown_people_are_refused(self) -> None:
        a = self.photos("a", 0, 5)
        self.cluster()
        pid = self.person_of(a[0])["id"]
        for target, source in ((pid, 999), (999, pid), (pid, pid)):
            with self.assertRaises(LookupError):
                face_service.merge_people(self.db, target, [source])
        self.assertEqual(self.person_of(a[0])["photo_count"], 5)


class TestMergeFolders(PeopleTestCase):
    def two_exported(self, mode: str = "hardlink") -> tuple[list[int], list[int], dict, dict]:
        a, b = self.photos("a", 0, 4), self.photos("b", 1, 3)
        self.cluster()
        taro, jiro = self.named(a[0], "太郎"), self.named(b[0], "次郎")
        return a, b, self.export(taro, mode=mode), self.export(jiro, mode=mode)

    def merge(self, target: int, source: int) -> dict:
        return face_service.merge_people(self.db, self.person_of(target)["id"], [self.person_of(source)["id"]])

    def test_links_move_into_the_folder_of_the_target(self) -> None:
        a, b, ex_a, ex_b = self.two_exported()
        res = self.merge(a[0], b[0])
        self.assertEqual((res["moved_files"], res["failed_files"]), (3, 0))
        self.assertEqual(len(self.folder("太郎")), 7)
        self.assertFalse(os.path.exists(os.path.join(self.out, "_AI_人物_次郎")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "b_0.jpg")))

        # 統合を戻すと、フォルダも元どおりになる
        face_service.undo_people_merge(self.db, res["merge_id"])
        self.assertEqual((len(self.folder("太郎")), len(self.folder("次郎"))), (4, 3))

        # 統合したあとに「出力」のほうを取り消しても、作ったリンクは残らない
        self.merge(a[0], b[0])
        face_service.undo_people_export_batch(self.db, ex_b["batch_id"])
        self.assertEqual(self.folder("太郎"), [f"a_{i}.jpg" for i in range(4)])
        face_service.undo_people_export_batch(self.db, ex_a["batch_id"])
        self.assertEqual(self.folder("太郎"), [])
        self.assertTrue(all(os.path.exists(os.path.join(self.root, f"b_{i}.jpg")) for i in range(3)))

    def test_moved_photos_go_along_and_can_still_return_home(self) -> None:
        a, b, _ex_a, ex_b = self.two_exported(mode="move")
        res = self.merge(a[0], b[0])
        self.assertEqual(res["moved_files"], 3)
        self.assertEqual(len(self.folder("太郎")), 7)
        self.assertEqual(sorted(self.person_of(a[0])["foldered_file_ids"]), sorted(a + b))
        for fid in b:
            self.assertTrue(os.path.exists(self.db.get_file_by_id(fid)["path"]))
        undone = face_service.undo_people_export_batch(self.db, ex_b["batch_id"])
        self.assertEqual((undone["restored"], undone["failed_ids"]), (3, []))
        self.assertTrue(os.path.exists(os.path.join(self.root, "b_0.jpg")))

    def test_undo_returns_moved_photos_to_the_old_person_folder(self) -> None:
        a, b, _ex_a, _ex_b = self.two_exported(mode="move")
        res = self.merge(a[0], b[0])
        face_service.undo_people_merge(self.db, res["merge_id"])
        self.assertEqual((len(self.folder("太郎")), len(self.folder("次郎"))), (4, 3))
        self.assertIn("次郎", self.db.get_file_by_id(b[0])["path"])
        self.assertEqual(self.person_of(b[0])["name"], "次郎")

    def test_a_photo_in_both_folders_is_kept_once(self) -> None:
        both = self.photo("both.jpg", _vector(0), _vector(1))
        a, b = self.photos("a", 0, 3), self.photos("b", 1, 3)
        self.cluster()
        taro, jiro = self.named(a[0], "太郎"), self.named(b[0], "次郎")
        self.export(taro)
        self.export(jiro)
        self.assertTrue(both in taro["file_ids"] and both in jiro["file_ids"])
        res = self.merge(a[0], b[0])
        self.assertEqual(self.folder("太郎"), sorted(["both.jpg"] + [f"a_{i}.jpg" for i in range(3)] + [f"b_{i}.jpg" for i in range(3)]))
        self.assertTrue(os.path.exists(os.path.join(self.root, "both.jpg")))
        face_service.undo_people_merge(self.db, res["merge_id"])
        self.assertEqual((len(self.folder("太郎")), len(self.folder("次郎"))), (4, 4))

    def test_different_photos_with_the_same_name_are_both_kept(self) -> None:
        a = [self.photo(f"x{i}/IMG_1.jpg", _vector(0, seed=i)) for i in range(2)]
        b = [self.photo(f"y{i}/IMG_1.jpg", _vector(1, seed=i)) for i in range(2)]
        self.cluster()
        taro, jiro = self.named(a[0], "太郎"), self.named(b[0], "次郎")
        self.export(taro)
        self.export(jiro)
        self.merge(a[0], b[0])
        kept = [open(os.path.join(self.out, "_AI_人物_太郎", n), "rb").read() for n in self.folder("太郎")]
        self.assertEqual(len(set(kept)), 4)

    def test_files_the_app_did_not_make_are_left_alone(self) -> None:
        a, b, _ex_a, _ex_b = self.two_exported()
        mine = os.path.join(self.out, "_AI_人物_次郎", "メモ.txt")
        with open(mine, "w", encoding="utf-8") as f:
            f.write("自分で置いたファイル")
        self.merge(a[0], b[0])
        self.assertEqual(self.folder("次郎"), ["メモ.txt"])

    def test_folder_takes_the_target_name_when_only_the_source_was_exported(self) -> None:
        a, b = self.photos("a", 0, 4), self.photos("b", 1, 3)
        self.cluster()
        self.named(a[0], "太郎")
        self.export(self.named(b[0], "次郎"))
        res = self.merge(a[0], b[0])
        self.assertEqual((len(self.folder("太郎")), self.folder("次郎")), (3, []))
        face_service.undo_people_merge(self.db, res["merge_id"])
        self.assertEqual((self.folder("太郎"), len(self.folder("次郎"))), ([], 3))

    def test_exporting_again_adds_only_what_is_missing(self) -> None:
        a = [self.photo(f"x{i}/IMG_1.jpg", _vector(0, seed=i)) for i in range(3)]
        self.cluster()
        taro = self.named(a[0], "太郎")
        self.export(taro)
        again = self.export(taro)
        self.assertEqual((again["hardlinked"], again["skipped"]), (0, 3))
        self.assertEqual(len(self.folder("太郎")), 3)


    def test_person_whose_photos_are_gone_does_not_get_a_folder_record(self) -> None:
        a, b = self.photos("a", 0, 3), self.photos("b", 1, 3)
        self.cluster()
        first, second = self.person_of(a[0]), self.person_of(b[0])
        self.export(first)
        for i in range(3):
            os.remove(os.path.join(self.root, f"b_{i}.jpg"))
        self.export(first, second)
        self.assertEqual(self.db.get_person_folders(second["id"]), [])


class TestSamePersonCandidates(PeopleTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.a = self.photos("a", 0, 5)
        # a に少し似ているが、自動では別になった人
        self.b = self.photos("b", 1, 4, lean=(0, 0.7))
        self.c = self.photos("c", 2, 4)
        face_service.cluster_faces(self.db, similarity_threshold=0.75, min_faces=2)

    def pairs(self) -> list[set[str]]:
        return [{p["a"]["name"], p["b"]["name"]} for p in face_service.suggest_same_people(self.db)["pairs"]]

    def expected(self) -> set[str]:
        return {self.person_of(self.a[0])["name"], self.person_of(self.b[0])["name"]}

    def test_shows_similar_people_with_sample_faces(self) -> None:
        found = face_service.suggest_same_people(self.db)
        self.assertEqual(self.pairs(), [self.expected()])
        self.assertEqual(found["total"], 1)
        pair = found["pairs"][0]
        self.assertGreater(pair["similarity"], 0.5)
        self.assertEqual({len(pair["a"]["faces"]), len(pair["b"]["faces"])}, {5, 4})
        self.assertEqual({f["photo_id"] for side in "ab" for f in pair[side]["faces"]}, set(self.a + self.b))

    def test_people_in_the_same_photo_are_not_suggested(self) -> None:
        for i in range(2):
            self.photo(f"together_{i}.jpg", _vector(0, seed=50 + i), _vector(1, (0, 0.7), seed=50 + i))
        face_service.cluster_faces(self.db, similarity_threshold=0.75, min_faces=2)
        self.assertEqual(self.pairs(), [])

    def test_answer_different_is_remembered_after_regrouping(self) -> None:
        pa, pb = self.person_of(self.a[0])["id"], self.person_of(self.b[0])["id"]
        mark = face_service.mark_different_people(self.db, pa, pb)
        self.assertEqual(self.pairs(), [])
        face_service.cluster_faces(self.db, similarity_threshold=0.75, min_faces=2)
        self.assertEqual(self.pairs(), [])
        self.db.unmark_different_faces(*mark)
        self.assertEqual(self.pairs(), [self.expected()])

    def test_hidden_people_are_not_suggested(self) -> None:
        self.db.set_person_ignored(self.person_of(self.b[0])["id"], True)
        self.assertEqual(self.pairs(), [])


class TestPeopleApi(PeopleTestCase):
    def test_merge_list_and_undo_through_the_api(self) -> None:
        a, b = self.photos("a", 0, 5), self.photos("b", 1, 4, lean=(0, 0.7))
        face_service.cluster_faces(self.db, similarity_threshold=0.75, min_faces=2)
        with mock.patch.object(state, "db", self.db):
            client = TestClient(app)
            pair = client.get("/api/people/same-candidates").json()["pairs"][0]
            ids = [pair["a"]["id"], pair["b"]["id"]]

            mark = client.post("/api/people/different", json={"person_ids": ids}).json()
            self.assertEqual(client.get("/api/people/same-candidates").json()["total"], 0)
            client.post("/api/people/different/undo", json={"face_ids": mark["face_ids"]})
            self.assertEqual(client.get("/api/people/same-candidates").json()["total"], 1)

            merged = client.post("/api/people/merge", json={"target_person_id": ids[0], "source_person_ids": ids[1:]})
            self.assertEqual(merged.status_code, 200)
            self.assertEqual(len(client.get("/api/people").json()["people"]), 1)
            merge_id = client.get("/api/people/merges").json()["merges"][0]["id"]
            self.assertEqual(client.post(f"/api/people/merges/{merge_id}/undo").status_code, 200)
            self.assertEqual(len(client.get("/api/people").json()["people"]), 2)

            self.assertEqual(client.post(f"/api/people/merges/{merge_id}/undo").status_code, 404)
            missing = client.post("/api/people/merge", json={"target_person_id": ids[0], "source_person_ids": [9999]})
            self.assertEqual(missing.status_code, 404)
        self.assertEqual(len(a) + len(b), 9)

    def test_reset_clears_merges_folders_and_answers(self) -> None:
        a, b, c = self.photos("a", 0, 5), self.photos("b", 1, 4), self.photos("c", 2, 4)
        self.cluster()
        face_service.mark_different_people(self.db, self.person_of(a[0])["id"], self.person_of(c[0])["id"])
        self.export(self.person_of(a[0]))
        face_service.merge_people(self.db, self.person_of(a[0])["id"], [self.person_of(b[0])["id"]])
        self.db.clear_face_data()
        for table in ("people", "people_merges", "people_folders", "people_different", "faces"):
            self.assertEqual(self.db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)

    def test_people_history_is_not_pushed_out_by_other_moves(self) -> None:
        a = self.photos("a", 0, 3)
        self.cluster()
        self.export(self.named(a[0], "太郎"))
        for i in range(12):
            self.db.record_move_history(f"other{i}", [(a[0], "x", "y", "_AI_食事")])
        with mock.patch.object(state, "db", self.db):
            batches = TestClient(app).get("/api/people/capabilities").json()["recent_batches"]
        self.assertEqual([b["categories"] for b in batches], [["_AI_人物_太郎"]])


if __name__ == "__main__":
    unittest.main()
