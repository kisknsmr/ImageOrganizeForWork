"""人物（顔）: 高精度モード。2 つ目の顔 AI（AuraFace, Apache-2.0）の特徴を、今ある顔の記録に足す。

SFace と AuraFace は間違え方が違うので、両方の特徴を合わせると、別人の混ざりが減る。
顔の番号も人物への割り当ても変えないので、付けた名前や統合はそのまま残る。
"""
from __future__ import annotations

import logging
import os
import threading
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Optional

import cv2
import numpy as np

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate

from .models import DETECT_MAX_SIDE, FACE_MODEL_ID, _models
from .photo import load_bgr

logger = logging.getLogger(__name__)

HQ_REPO = "fal/AuraFace-v1"
HQ_FILE = "glintr100.onnx"
#: 中身が変わると前の特徴と比べられなくなるので、版を固定する
HQ_REVISION = "af6d057c9b0ec4071d4c49c80e3539258798b609"
#: 顔を切り出すときの写真の長辺（px）。大きめに読むと、小さい顔が鮮明になる
_CROP_MAX_SIDE = 1280
_SAME_BOX_IOU = 0.5

Box = tuple[float, float, float, float]


class _AuraFaceEngine:
    """AuraFace の読み込みと計算。1 顔ずつしか受け付けない形のモデルなので、順番に計算する。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._session = None

    def ensure_loaded(self, status_cb: Optional[StatusCallback] = None) -> None:
        with self._lock:
            if self._session is not None:
                return
            import onnxruntime as ort
            from huggingface_hub import hf_hub_download

            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            try:
                path = hf_hub_download(HQ_REPO, HQ_FILE, revision=HQ_REVISION, local_files_only=True)
            except Exception:
                if status_cb:
                    status_cb("高精度の顔 AI（AuraFace・約 260MB）をダウンロード中...")
                path = hf_hub_download(HQ_REPO, HQ_FILE, revision=HQ_REVISION)
            available = ort.get_available_providers()
            providers = [p for p in ("DmlExecutionProvider", "CPUExecutionProvider") if p in available]
            self._session = ort.InferenceSession(path, providers=providers)

    def encode(self, face_bgr: np.ndarray) -> np.ndarray:
        """112×112 の顔画像から、長さ 1 にそろえた 512 個の特徴を作る。"""
        self.ensure_loaded()
        rgb = (face_bgr[:, :, ::-1].astype(np.float32) - 127.5) / 127.5
        with self._lock:
            name = self._session.get_inputs()[0].name
            out = self._session.run(None, {name: rgb.transpose(2, 0, 1)[None]})[0][0]
        return out / max(float(np.linalg.norm(out)), 1e-12)


_engine = _AuraFaceEngine()


def _overlap(a: Box, b: Box) -> float:
    """2 つの四角の重なり具合（0〜1）。"""
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    shared = width * height
    return shared / max(a[2] * a[3] + b[2] * b[3] - shared, 1e-12)


def match_boxes(stored: dict[int, Box], found: list[Box]) -> dict[int, int]:
    """記録にある顔 {顔の番号: 四角} と、いま見つけた四角を対応させる。{顔の番号: found の何番目か}"""
    pairs = sorted(
        ((_overlap(box, other), face_id, k) for face_id, box in stored.items() for k, other in enumerate(found)),
        reverse=True)
    matched: dict[int, int] = {}
    for overlap, face_id, k in pairs:
        if overlap >= _SAME_BOX_IOU and face_id not in matched and k not in matched.values():
            matched[face_id] = k
    return matched


def crop_known_faces(path: str, extension: str, boxes: dict[int, Box]) -> dict[int, np.ndarray]:
    """記録にある顔を写真の中で見つけ直し、向きをそろえて 112×112 に切り出す。"""
    photo = load_bgr(path, extension, _CROP_MAX_SIDE)
    if photo is None:
        return {}
    # 記録を作ったときと同じ大きさで探すと、同じ顔が見つかる
    scale = max(1.0, max(photo.shape[:2]) / DETECT_MAX_SIDE)
    small = photo if scale == 1.0 else cv2.resize(
        photo, (round(photo.shape[1] / scale), round(photo.shape[0] / scale)), interpolation=cv2.INTER_AREA)
    height, width = small.shape[:2]
    detector, recognizer = _models.get_thread_models()
    detector.setInputSize((width, height))
    _, faces = detector.detect(small)
    if faces is None:
        return {}
    found = [(f[0] / width, f[1] / height, f[2] / width, f[3] / height) for f in faces.tolist()]
    crops = {}
    for face_id, k in match_boxes(boxes, found).items():
        face = faces[k].copy()
        face[:14] *= scale
        crops[face_id] = recognizer.alignCrop(photo, face)
    return crops


def refine_faces(
    db: DatabaseManager,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """まだ高精度の特徴が無い顔だけを計算して保存する。途中で止めても、次は続きから始まる。"""
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    todo = deque(db.get_files_needing_face_hq(FACE_MODEL_ID))
    total = len(todo)
    result = {"files": 0, "faces": 0, "stopped": False}
    if total == 0:
        return result
    _engine.ensure_loaded(emit)
    prog(0, total)

    workers = max(2, min(8, config.ANALYZE_WORKERS))
    waiting: deque[tuple[dict[int, Box], Future]] = deque()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while todo or waiting:
            pause_wait()
            if stop():
                result["stopped"] = True
                for _boxes, future in waiting:
                    future.cancel()
                break
            while todo and len(waiting) < workers * 3:
                path, extension, boxes = todo.popleft()
                waiting.append((boxes, pool.submit(crop_known_faces, path, extension, boxes)))
            boxes, future = waiting.popleft()
            try:
                crops = future.result()
            except Exception as exc:
                logger.warning("face crop failed: %s", exc)
                crops = {}
            # 見つけ直せなかった顔は空で記録し、何度も読み直さないようにする
            db.save_face_hq([
                (face_id, _engine.encode(crops[face_id]).astype(np.float32).tobytes() if face_id in crops else b"")
                for face_id in boxes
            ])
            result["files"] += 1
            result["faces"] += len(crops)
            if result["files"] % 10 == 0 or result["files"] == total:
                prog(result["files"], total)
                emit(f"高精度の顔 AI で読み直し中: {result['files']:,} / {total:,} 枚")
    return result
