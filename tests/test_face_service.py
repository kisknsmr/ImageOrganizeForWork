"""
Phase 2 顔認識クラスタリング・名前付け・統合・NTFS ハードリンク出力＆Undo テスト。
"""
from __future__ import annotations

import os
import tempfile
import unittest

import numpy as np

from src.database import DatabaseManager
from src.services import face_service
from src.services.scan_analyze_service import compare_with_disk


class TestFaceService(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "library")
        os.makedirs(self.root, exist_ok=True)
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.db = DatabaseManager(self.db_path)
        self.db.set_setting("root_path", self.root)

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def _add_face(self, rel_name: str, axis: int, score: float = 0.92, noise: float = 0.05) -> int:
        full = os.path.join(self.root, rel_name)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if not os.path.exists(full):
            with open(full, "wb") as f:
                f.write(b"fake-photo-data-" + rel_name.encode("utf-8"))
        self.db.insert_file(full, os.path.getsize(full), 1700000000.0)
        fid = self.db.get_file_id_by_path(full)

        rng = np.random.default_rng(abs(hash((rel_name, axis))) % (2**32))
        v = rng.normal(0.0, noise, size=128).astype(np.float32)
        v[axis] += 1.0
        v = v / np.linalg.norm(v)
        self.db.save_face_scan_batch(
            face_service.FACE_MODEL_ID,
            [(fid, 1)],
            [(fid, 0.2, 0.2, 0.3, 0.3, score, v.tobytes())],
        )
        return fid

    def test_clusters_faces_preserves_named_and_merges(self) -> None:
        # 人物A: 4枚、人物B: 3枚、通行人C: 1枚
        for i in range(4):
            self._add_face(f"a_{i}.jpg", axis=0)
        for i in range(3):
            self._add_face(f"b_{i}.jpg", axis=1)
        self._add_face("passerby.jpg", axis=2)

        res = face_service.cluster_faces(self.db, similarity_threshold=0.42, min_faces=2)
        self.assertEqual(res["people_count"], 2)
        people = self.db.list_people_summary()
        self.assertEqual([p["photo_count"] for p in people], [4, 3])

        # 人物A に名前を付ける → 新しい顔を追加して再クラスタリングしても名前が保持＆自動紐付けされる
        pid_a = people[0]["id"]
        pid_b = people[1]["id"]
        self.assertTrue(self.db.rename_person(pid_a, "太郎"))
        self._add_face("a_new.jpg", axis=0)

        face_service.cluster_faces(self.db, similarity_threshold=0.42, min_faces=2)
        people2 = self.db.list_people_summary()
        by_name = {p["name"]: p for p in people2}
        self.assertIn("太郎", by_name)
        self.assertEqual(by_name["太郎"]["photo_count"], 5)

        # 統合テスト: 残りの人物を「太郎」へ統合
        other = [p for p in people2 if p["id"] != pid_a][0]
        self.assertNotEqual(other["id"], pid_a)
        merged_cnt = self.db.merge_people(pid_a, [other["id"]])
        self.assertEqual(merged_cnt, 3)
        people3 = self.db.list_people_summary()
        self.assertEqual(len(people3), 1)
        self.assertEqual(people3[0]["photo_count"], 8)
        self.assertEqual(pid_b > 0, True)

    def test_hardlink_export_and_safe_undo_leaves_originals_intact(self) -> None:
        # すでに _AI_ゴルフ/ に分類済みの写真も顔スキャン・ハードリンク出力できること
        fids = [self._add_face(f"_AI_ゴルフ/golf_{i}.jpg", axis=0) for i in range(3)]
        face_service.cluster_faces(self.db, similarity_threshold=0.42, min_faces=2)
        people = self.db.list_people_summary()
        self.assertEqual(len(people), 1)

        out = face_service.export_people_folders(
            self.db,
            destination_root=self.root,
            people_items=[{"name": "太郎", "file_ids": fids}],
            mode="hardlink",
        )
        self.assertEqual(out["hardlinked"], 3)
        self.assertEqual(out["copied"], 0)
        self.assertIsNotNone(out["batch_id"])

        person_dir = os.path.join(self.root, "_AI_人物_太郎")
        self.assertTrue(os.path.isdir(person_dir))
        self.assertEqual(len(os.listdir(person_dir)), 3)

        # 近道（ハードリンク）のある _AI_人物_ フォルダは、次回ディスク走査で数えない（元の 3 枚だけ）
        orig0 = os.path.join(self.root, "_AI_ゴルフ", "golf_0.jpg")
        link0 = os.path.join(person_dir, "golf_0.jpg")
        self.assertTrue(os.path.samefile(orig0, link0))
        self.assertEqual(compare_with_disk(self.db, self.root)["disk_count"], 3)

        # Undo: ハードリンクと空の _AI_人物_太郎 だけ消え、_AI_ゴルフ の原本は 100% 無傷！
        undone = face_service.undo_people_export_batch(self.db, out["batch_id"])
        self.assertEqual(undone["removed_links"], 3)
        self.assertFalse(os.path.exists(person_dir))
        for i in range(3):
            self.assertTrue(os.path.exists(os.path.join(self.root, "_AI_ゴルフ", f"golf_{i}.jpg")))


if __name__ == "__main__":
    unittest.main()
