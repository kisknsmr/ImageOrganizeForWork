"""人物（顔）: 顔検出・顔特徴のモデル（YuNet / SFace）の定数と、モデルファイルの用意。"""
from __future__ import annotations

import logging
import os
import threading
from typing import Optional

import cv2

from src.services.callbacks import StatusCallback
from src.utils import AI_PEOPLE_PREFIX

logger = logging.getLogger(__name__)


YUNET_REPO = "opencv/face_detection_yunet"


YUNET_FILE = "face_detection_yunet_2023mar.onnx"


SFACE_REPO = "opencv/face_recognition_sface"


SFACE_FILE = "face_recognition_sface_2021dec.onnx"


FACE_MODEL_ID = "yunet-2023mar+sface-2021dec"


DETECT_MAX_SIDE = 640


MIN_FACE_PX = 24


DEFAULT_DET_SCORE = 0.72


DEFAULT_SIMILARITY_THRESHOLD = 0.42


def runtime_capabilities() -> dict:
    """YuNet + SFace の利用可否を返す。"""
    yn_ok = hasattr(cv2, "FaceDetectorYN")
    sf_ok = hasattr(cv2, "FaceRecognizerSF")
    try:
        import huggingface_hub  # noqa: F401
        hf_ok = True
    except Exception:
        hf_ok = False
    ok = yn_ok and sf_ok and hf_ok
    return {
        "available": ok,
        "opencv_version": cv2.__version__,
        "model_id": FACE_MODEL_ID,
        "detector": "OpenCV YuNet (MIT)",
        "recognizer": "OpenCV SFace (Apache-2.0)",
        "ai_people_prefix": AI_PEOPLE_PREFIX,
        "error": None if ok else "OpenCV FaceDetectorYN/FaceRecognizerSF または huggingface-hub が未導入です",
    }


class FaceModelPaths:
    """YuNet / SFace の ONNX モデルパスをキャッシュ管理する。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._yunet_path: Optional[str] = None
        self._sface_path: Optional[str] = None
        self._local = threading.local()

    def ensure_models(self, status_cb: Optional[StatusCallback] = None) -> tuple[str, str]:
        with self._lock:
            if self._yunet_path and self._sface_path:
                return self._yunet_path, self._sface_path
            from huggingface_hub import hf_hub_download

            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            if status_cb:
                status_cb("顔認識モデル (YuNet / SFace) を準備中...")
            try:
                yn = hf_hub_download(YUNET_REPO, YUNET_FILE, local_files_only=True)
                sf = hf_hub_download(SFACE_REPO, SFACE_FILE, local_files_only=True)
            except Exception:
                yn = hf_hub_download(YUNET_REPO, YUNET_FILE)
                sf = hf_hub_download(SFACE_REPO, SFACE_FILE)
            self._yunet_path = yn
            self._sface_path = sf
            return yn, sf

    def get_thread_models(self) -> tuple[cv2.FaceDetectorYN, cv2.FaceRecognizerSF]:
        yn_path, sf_path = self.ensure_models()
        det = getattr(self._local, "det", None)
        rec = getattr(self._local, "rec", None)
        if det is None or rec is None:
            det = cv2.FaceDetectorYN.create(yn_path, "", (DETECT_MAX_SIDE, DETECT_MAX_SIDE), DEFAULT_DET_SCORE, 0.3, 50)
            rec = cv2.FaceRecognizerSF.create(sf_path, "")
            self._local.det = det
            self._local.rec = rec
        return det, rec


_models = FaceModelPaths()
