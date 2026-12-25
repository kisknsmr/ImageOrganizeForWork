"""高精度モード（2 つ目の顔 AI の特徴を足して見分ける）のテスト。"""
from __future__ import annotations

from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

from src.api import state
from src.api_server import app
from src.services import face_service
from src.services.face_service import refine, scan
from tests.test_people_merge import PeopleTestCase, _vector


def _hq(axis: int, seed: int = 0) -> bytes:
    v = np.random.default_rng(seed * 100 + axis).normal(0.0, 0.005, size=512).astype(np.float32)
    v[axis] += 1.0
    return (v / np.linalg.norm(v)).tobytes()


class TestFaceRefine(PeopleTestCase):
    def face_ids(self, fid: int) -> list[int]:
        return [r[0] for r in self.db.conn.execute("SELECT id FROM faces WHERE file_id = ? ORDER BY id", (fid,))]

    def two_people_that_look_alike(self) -> tuple[list[int], list[int]]:
        """今の AI では同じ人に見え、2 つ目の AI では別人と分かる 2 人。"""
        a, b = self.photos("a", 0, 5), self.photos("b", 1, 4, lean=(0, 0.8))
        self.db.save_face_hq([(self.face_ids(f)[0], _hq(0, i)) for i, f in enumerate(a)])
        self.db.save_face_hq([(self.face_ids(f)[0], _hq(1, i)) for i, f in enumerate(b)])
        return a, b

    def sizes(self) -> list[int]:
        face_service.cluster_faces(self.db)
        return [p["photo_count"] for p in self.db.list_people_summary()]

    def test_high_quality_separates_people_that_look_alike(self) -> None:
        self.two_people_that_look_alike()
        self.assertEqual(self.sizes(), [9])
        self.db.set_face_hq_enabled(True)
        self.assertEqual(self.sizes(), [5, 4])

    def test_waits_until_every_face_is_ready(self) -> None:
        self.two_people_that_look_alike()
        self.db.set_face_hq_enabled(True)
        self.photos("late", 0, 2)
        self.assertFalse(face_service.uses_high_quality(self.db))
        self.assertEqual(self.sizes(), [11])

    def test_job_reads_only_the_faces_that_are_missing(self) -> None:
        self.two_people_that_look_alike()
        new = self.photo("new.jpg", _vector(0, seed=5), _vector(3, seed=5))
        first, second = self.face_ids(new)
        asked: list[str] = []

        def fake_crops(path: str, _ext: str, boxes: dict) -> dict:
            asked.append(path)
            # 2 つ目の顔は、写真の中で見つけ直せなかった
            return {first: np.zeros((112, 112, 3), np.uint8)} if set(boxes) == {first, second} else {}

        engine = mock.Mock()
        engine.encode.return_value = np.frombuffer(_hq(0), np.float32)
        with mock.patch.object(refine, "crop_known_faces", fake_crops), mock.patch.object(refine, "_engine", engine):
            res = refine.refine_faces(self.db)
            self.assertEqual((res["files"], res["faces"], res["stopped"]), (1, 1, False))
            self.assertEqual(len(asked), 1)
            self.assertEqual(refine.refine_faces(self.db)["files"], 0)
        self.assertEqual(self.db.count_files_needing_face_hq(face_service.FACE_MODEL_ID), 0)

    def test_stopping_keeps_what_was_done(self) -> None:
        self.photos("a", 0, 5)
        engine = mock.Mock()
        engine.encode.return_value = np.frombuffer(_hq(0), np.float32)
        crops = mock.Mock(side_effect=lambda _p, _e, boxes: {k: np.zeros((112, 112, 3), np.uint8) for k in boxes})
        with mock.patch.object(refine, "crop_known_faces", crops), mock.patch.object(refine, "_engine", engine):
            res = refine.refine_faces(self.db, should_stop=lambda: engine.encode.call_count >= 2)
        self.assertTrue(res["stopped"])
        self.assertEqual(self.db.count_files_needing_face_hq(face_service.FACE_MODEL_ID), 3)

    def test_scan_still_groups_people_when_the_model_cannot_be_downloaded(self) -> None:
        self.photos("a", 0, 4)
        self.db.set_face_hq_enabled(True)
        messages: list[str] = []
        engine = mock.Mock()
        engine.ensure_loaded.side_effect = OSError("offline")
        with mock.patch.object(refine, "_engine", engine), mock.patch.object(scan._models, "ensure_models"):
            res = face_service.run_face_scan_job(self.db, status_cb=messages.append)
        self.assertEqual(res["people_count"], 1)
        self.assertIn("高精度", messages[-1])

    def test_scan_reads_the_missing_faces_first(self) -> None:
        self.photos("a", 0, 4)
        self.db.set_face_hq_enabled(True)
        engine = mock.Mock()
        engine.encode.return_value = np.frombuffer(_hq(0), np.float32)
        crops = mock.Mock(side_effect=lambda _p, _e, boxes: {k: np.zeros((112, 112, 3), np.uint8) for k in boxes})
        with mock.patch.object(refine, "crop_known_faces", crops), mock.patch.object(refine, "_engine", engine), \
                mock.patch.object(scan._models, "ensure_models"):
            face_service.run_face_scan_job(self.db)
        self.assertTrue(face_service.uses_high_quality(self.db))

    def test_finds_the_stored_face_again_in_the_photo(self) -> None:
        found = [(0.11, 0.21, 0.3, 0.3), (0.6, 0.2, 0.2, 0.2)]
        stored = {7: (0.6, 0.2, 0.21, 0.2), 8: (0.1, 0.2, 0.3, 0.3), 9: (0.4, 0.8, 0.1, 0.1)}
        self.assertEqual(refine.match_boxes(stored, found), {7: 1, 8: 0})

    def test_api_switches_the_mode(self) -> None:
        self.photos("a", 0, 3)
        with mock.patch.object(state, "db", self.db):
            client = TestClient(app)
            hq = client.get("/api/people/capabilities").json()["high_quality"]
            self.assertEqual((hq["enabled"], hq["pending_files"], hq["active"]), (False, 3, False))
            self.assertTrue(client.post("/api/people/high-quality", json={"enabled": True}).json()["enabled"])
            self.assertTrue(client.get("/api/people/capabilities").json()["high_quality"]["enabled"])
