"""
ピンボケの判定（くっきり度）のテスト。

以前の測り方は、画素数の多い写真や、無地の部分が多い写真ほど「ぼけている」と誤判定していた。
"""
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import config
from src.database import DatabaseManager
from src.services.scan_analyze_service.analyze import _blur_from_gray

LIMIT = config.DEFAULT_BLUR_THRESHOLD


def _scene(width: int, plain: float = 0.0) -> np.ndarray:
    """図形と文字の写った絵。plain は無地にする割合（上から）"""
    rng = np.random.default_rng(3)
    img = np.full((3000, 4000), 128, np.uint8)
    for _ in range(400):
        x, y = int(rng.integers(0, 3900)), int(rng.integers(0, 2900))
        w, h = (int(v) for v in rng.integers(20, 300, 2))
        cv2.rectangle(img, (x, y), (x + w, y + h), int(rng.integers(0, 256)), -1)
        cv2.putText(img, "photo", (x, y), cv2.FONT_HERSHEY_SIMPLEX, 3, int(rng.integers(0, 256)), 8)
    img[: int(3000 * plain)] = 128
    return cv2.resize(img, (width, width * 3 // 4), interpolation=cv2.INTER_AREA)


def _out_of_focus(img: np.ndarray, percent: float = 0.4) -> np.ndarray:
    return cv2.GaussianBlur(img, (0, 0), img.shape[1] * percent / 100)


def _shaken(img: np.ndarray, percent: float = 1.2) -> np.ndarray:
    """横方向だけの手ブレ（縦の線だけがにじむ）"""
    n = max(3, int(img.shape[1] * percent / 100))
    return cv2.filter2D(img, -1, np.full((1, n), 1 / n))


class TestBlurScore(unittest.TestCase):
    def test_sharp_and_blurred_are_separated_at_any_resolution(self):
        for width in (800, 1600, 4000):
            with self.subTest(width=width):
                img = _scene(width)
                self.assertGreater(_blur_from_gray(img), LIMIT)
                self.assertLess(_blur_from_gray(_out_of_focus(img)), LIMIT)
                self.assertLess(_blur_from_gray(_shaken(img)), LIMIT)

    def test_extreme_blur_is_found(self):
        """何が写っているか分からないほどぼけると、明るさが1段ずつ変わる。その段差を輪郭と間違えない"""
        img = _scene(1600)
        for percent in (1, 3, 6):
            with self.subTest(percent=percent):
                self.assertLess(_blur_from_gray(_out_of_focus(img, percent)), LIMIT)

    def test_traces_of_jpeg_saving_are_not_outlines(self):
        """小さな写真を JPEG で保存すると、ぼけた面にもわずかな段差が出る"""
        for seed in range(4):
            with self.subTest(seed=seed):
                noise = np.random.default_rng(seed).integers(0, 255, (30, 40), np.uint8)
                img = cv2.resize(noise, (400, 300), interpolation=cv2.INTER_NEAREST)
                saved = cv2.imdecode(cv2.imencode(".jpg", _out_of_focus(img, 5))[1], cv2.IMREAD_GRAYSCALE)
                self.assertLess(_blur_from_gray(saved), LIMIT)

    def test_mostly_plain_photo_is_not_called_blurred(self):
        """空や壁が大部分でも、写っているものがくっきりしていれば候補にしない"""
        for plain in (0.7, 0.9):
            with self.subTest(plain=plain):
                self.assertGreater(_blur_from_gray(_scene(4000, plain=plain)), LIMIT)

    def test_result_is_a_positive_number_up_to_100(self):
        """0 は「判定できなかった」の印なので、判定できた写真には使わない"""
        for img in (np.zeros((900, 1200), np.uint8), np.full((5, 7), 200, np.uint8), np.zeros((1, 1), np.uint8),
                    _scene(1200), np.random.default_rng(1).integers(0, 256, (600, 800), dtype=np.uint8)):
            score = _blur_from_gray(img)
            self.assertTrue(0 < score <= 100, (img.shape, score))


class TestOldScoresAreRecalculated(unittest.TestCase):
    """測り方を変えたので、以前の数値は新しいしきい値と比べられない"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "t.db")
        db = DatabaseManager(self.path)
        for name, score in (("photo.jpg", 12.5), ("movie.mp4", 0.0)):
            path = os.path.join(self.tmp.name, name)
            db.insert_file(path, 10, 1.0)
            db.update_analysis_result(db.get_file_id_by_path(path), "md5", "00ff00ff00ff00ff", score)
        db.close()

    def state(self, db) -> dict:
        with db.lock:
            return {name: (score, analyzed is not None, md5) for name, score, analyzed, md5 in db.conn.execute(
                "SELECT filename, blur_score, analyzed_at, hash_value FROM files")}

    def test_old_score_is_cleared_once(self):
        db = DatabaseManager(self.path)
        with db.lock:
            db.conn.execute("DELETE FROM settings WHERE key = 'blur_method'")
            db.conn.commit()
        db.close()
        db = DatabaseManager(self.path)
        self.addCleanup(db.close)
        # 重複・類似の結果は残し、ピンボケだけを測り直す。動画は対象外
        self.assertEqual(self.state(db), {"photo.jpg": (None, False, "md5"), "movie.mp4": (0.0, True, "md5")})
        self.assertEqual(db.get_unprocessed_count(), 1)

    def test_new_scores_survive_a_restart(self):
        db = DatabaseManager(self.path)
        self.addCleanup(db.close)
        self.assertEqual(self.state(db)["photo.jpg"], (12.5, True, "md5"))


if __name__ == "__main__":
    unittest.main()
