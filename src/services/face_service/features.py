"""人物（顔）: 顔どうしを比べるための特徴と、その基準。"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from src.database import DatabaseManager

from .models import DEFAULT_SIMILARITY_THRESHOLD, FACE_MODEL_ID

#: 検出スコアがこれ以上なら「はっきり写った顔」
CLEAR_FACE_SCORE = 0.88
#: 高精度モードで、同じ人とみなす類似のおすすめの値
HQ_SIMILARITY_THRESHOLD = 0.46


@dataclass
class FaceFeatures:
    """顔の特徴と、似ている度合いの基準（2026-12-26 に、実際の写真で比べて決めた）。"""

    vectors: np.ndarray
    #: 同じ人とみなす類似の、おすすめの値
    recommended: float
    #: 不鮮明な顔を付け足すのに要る類似
    unclear: float
    #: これ以上似ている組どうしは、自動で 1 人にまとめる
    auto_merge: float
    #: 「同じ人かも？」に出す類似
    suggest: float


def center_of(vectors: np.ndarray) -> np.ndarray:
    mean = vectors.mean(axis=0)
    return mean / max(float(np.linalg.norm(mean)), 1e-12)


def _unit(matrix: np.ndarray) -> np.ndarray:
    return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)


def uses_high_quality(db: DatabaseManager) -> bool:
    """高精度モードが入で、全部の顔の準備ができているか。1 つでも足りなければ、今までの特徴だけで比べる。"""
    return db.is_face_hq_enabled() and db.count_files_needing_face_hq(FACE_MODEL_ID) == 0


def recommended_similarity(db: DatabaseManager) -> float:
    return HQ_SIMILARITY_THRESHOLD if uses_high_quality(db) else DEFAULT_SIMILARITY_THRESHOLD


def load_features(db: DatabaseManager, rows: list[tuple]) -> FaceFeatures:
    """load_all_faces の行から特徴を作る。高精度モードでは、2 つの AI の特徴を同じ重みで合わせる。"""
    base = _unit(np.vstack([np.frombuffer(row[9], dtype=np.float32) for row in rows]))
    if not uses_high_quality(db):
        return FaceFeatures(base, recommended=DEFAULT_SIMILARITY_THRESHOLD, unclear=0.55, auto_merge=0.65, suggest=0.55)
    extra = np.zeros((len(rows), 512), dtype=np.float32)
    for k, row in enumerate(rows):
        if row[11]:
            extra[k] = np.frombuffer(row[11], dtype=np.float32)
    return FaceFeatures(
        _unit(np.hstack([base, _unit(extra)])), recommended=HQ_SIMILARITY_THRESHOLD, unclear=0.52, auto_merge=0.6, suggest=0.5)
