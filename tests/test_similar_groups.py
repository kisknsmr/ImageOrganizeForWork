"""
_similar_groups（pHash 類似グループ化）のテスト。
numpy でベクトル化した実装が、素朴なハミング距離計算と同じ結果になることを担保する。
"""
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.database import DatabaseManager
from src.services.ai_category_service import MODEL_ID
from src.utils import hamming_dist


def naive_groups(items, distance):
    """修正前と同じ素朴な貪欲グルーピング（期待値の基準）"""
    visited = set()
    groups = []
    for item in items:
        if item["id"] in visited:
            continue
        members = [o for o in items
                   if o["id"] not in visited and hamming_dist(item["hash"], o["hash"]) <= distance]
        if len(members) < 2:
            continue
        for m in members:
            visited.add(m["id"])
        groups.append([m["id"] for m in members])
    return groups


class TestSimilarGroups(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db = DatabaseManager(os.path.join(self.temp_dir, "t.db"))
        import src.api.state as state
        from src.api.routes import cleanup as srv
        self.srv = srv
        self.state = state
        self._orig_db = state.db
        state.db = self.db

    def tearDown(self):
        self.state.db = self._orig_db
        self.db.close()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _add(self, name: str, phash: str) -> int:
        path = os.path.join(self.temp_dir, name)
        with open(path, "w") as fp:
            fp.write("x")
        self.db.insert_file(path, 10, 1234567890.0)
        fid = self.db.conn.execute("SELECT id FROM files WHERE path=?", (path,)).fetchone()[0]
        self.db.update_analysis_result(fid, "q", phash, 10.0)
        return fid

    def test_identical_hashes_group_together(self):
        a = self._add("a.jpg", "ffffffffffffffff")
        b = self._add("b.jpg", "ffffffffffffffff")
        self._add("c.jpg", "0000000000000000")
        groups, scanned, available = self.srv._similar_groups(distance=2, max_items=100)
        self.assertEqual(scanned, 3)
        self.assertEqual(available, 3)
        self.assertEqual(len(groups), 1)
        self.assertCountEqual([i["id"] for i in groups[0]["items"]], [a, b])

    def test_distance_boundary_is_inclusive(self):
        # 1 ビットだけ違う
        self._add("a.jpg", "0000000000000000")
        self._add("b.jpg", "0000000000000001")
        self.assertEqual(len(self.srv._similar_groups(distance=1, max_items=100)[0]), 1)
        self.assertEqual(len(self.srv._similar_groups(distance=0, max_items=100)[0]), 0)

    def test_matches_naive_implementation(self):
        """ランダムなハッシュ集合で素朴実装と一致すること"""
        import random
        random.seed(20260812)
        items = []
        for i in range(60):
            h = random.getrandbits(64)
            fid = self._add(f"f{i}.jpg", f"{h:016x}")
            items.append({"id": fid, "hash": h})

        for distance in (0, 3, 8, 16):
            expected = naive_groups(items, distance)
            groups, _scanned, _available = self.srv._similar_groups(distance=distance, max_items=100)
            actual = [[i["id"] for i in g["items"]] for g in groups]
            self.assertEqual(len(actual), len(expected), f"distance={distance} のグループ数が不一致")
            for got, want in zip(actual, expected):
                self.assertCountEqual(got, want, f"distance={distance} のメンバーが不一致")

    def _add_with_ai(self, name: str, phash: str, vector, taken_at=None, source="exif") -> int:
        fid = self._add(name, phash)
        vec = np.zeros(512, dtype=np.float32)
        vec[:len(vector)] = vector
        vec /= np.linalg.norm(vec)
        self.db.save_embeddings_batch([(fid, MODEL_ID, 512, vec.tobytes())])
        if taken_at is not None:
            self.db.save_file_exif_batch([(fid, taken_at, source, None, None)])
        return fid

    def _groups(self, distance=5):
        return [sorted(i["id"] for i in g["items"])
                for g in self.srv._similar_groups(distance=distance, max_items=100)[0]]

    def test_ai_rejects_a_different_photo_with_the_same_layout(self):
        """明暗の並びが同じでも、写っているものが違う写真（別々の書類など）は組にしない"""
        a = self._add_with_ai("a.jpg", "00000000000000ff", [1, 0])
        b = self._add_with_ai("b.jpg", "00000000000000fe", [1, 0.2])
        self._add_with_ai("other.jpg", "00000000000000ff", [0.6, 0.8])
        self.assertEqual(self._groups(), [[a, b]])

    def test_ai_confirms_a_slightly_different_layout(self):
        """AI が同じ場面だと確かめられるときは、指定の 2 倍まで並びの違いを許す"""
        a = self._add_with_ai("a.jpg", "0000000000000000", [1, 0])
        b = self._add_with_ai("b.jpg", "00000000000003ff", [1, 0.1])  # 10 か所違う
        self._add_with_ai("c.jpg", "0000000000ffffff", [1, 0.1])  # 24 か所違う
        self.assertEqual(self._groups(distance=5), [[a, b]])
        self.assertEqual(self._groups(distance=4), [])

    def test_burst_shots_are_grouped_even_when_the_camera_moved(self):
        a = self._add_with_ai("a.jpg", "0000000000000000", [1, 0], taken_at=1000.0)
        b = self._add_with_ai("b.jpg", "ffffffff00000000", [1, 0.1], taken_at=1008.0)
        self._add_with_ai("later.jpg", "00000000ffffffff", [1, 0.1], taken_at=1060.0)
        self._add_with_ai("guessed.jpg", "0f0f0f0f0f0f0f0f", [1, 0.1], taken_at=1001.0, source="mtime")
        self.assertEqual(self._groups(), [[a, b]])
        self.assertEqual(self._groups(distance=0), [])

    def test_photos_without_ai_results_still_use_the_layout_only(self):
        a = self._add("a.jpg", "00000000000000ff")
        b = self._add_with_ai("b.jpg", "00000000000000fe", [1, 0])
        self.assertEqual(self._groups(), [[a, b]])

    def test_whole_library_is_compared_by_default(self):
        from fastapi.testclient import TestClient

        from src.api_server import app
        with self.db.lock:
            self.db.conn.executemany(
                "INSERT INTO files (path, filename, extension, size, mtime, status, p_hash) "
                "VALUES (?, ?, '.jpg', 1, 1, 'analyzed', ?)",
                [(os.path.join(self.temp_dir, f"{i}.jpg"), f"{i}.jpg", f"{h:016x}")
                 for i, h in enumerate(np.random.default_rng(1).integers(0, 2**63, 6000).tolist())])
            self.db.conn.execute("UPDATE files SET p_hash = 'ffffffffffffffff' WHERE filename IN ('0.jpg', '5999.jpg')")
            self.db.conn.commit()
        res = TestClient(app).get("/api/similar?distance=0").json()
        self.assertEqual((res["scanned"], res["truncated"]), (6000, False))
        self.assertEqual([[i["filename"] for i in g["items"]] for g in res["groups"]], [["0.jpg", "5999.jpg"]])

    def test_empty_phash_is_ignored(self):
        """解析スキップ分（空文字）は候補にしない"""
        path = os.path.join(self.temp_dir, "skipped.mp4")
        with open(path, "w") as fp:
            fp.write("x")
        self.db.insert_file(path, 10, 1234567890.0)
        fid = self.db.conn.execute("SELECT id FROM files WHERE path=?", (path,)).fetchone()[0]
        self.db.update_analysis_result(fid, "q", "", 0.0)
        groups, scanned, available = self.srv._similar_groups(distance=5, max_items=100)
        self.assertEqual((len(groups), scanned, available), (0, 0, 0))

    def test_max_items_truncation_is_reported(self):
        for i in range(5):
            self._add(f"f{i}.jpg", "ffffffffffffffff")
        groups, scanned, available = self.srv._similar_groups(distance=2, max_items=3)
        self.assertEqual(scanned, 3)
        self.assertEqual(available, 5)
        self.assertEqual(groups[0]["count"], 3)

    def test_no_group_for_single_file(self):
        self._add("solo.jpg", "abcdefabcdefabcd")
        self.assertEqual(self.srv._similar_groups(distance=5, max_items=100)[0], [])


if __name__ == '__main__':
    unittest.main()
