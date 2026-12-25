"""人物（顔）: 顔を調べるための写真の読み込み。"""
from __future__ import annotations

import os
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

from src.config import config


def load_bgr(path: str, extension: str, max_side: int) -> Optional[np.ndarray]:
    """画像を EXIF 回転反映済み BGR (長辺最大 max_side px) で読み込む。"""
    if not path or not os.path.exists(path):
        return None
    ext = (extension or os.path.splitext(path)[1]).lower()
    if ext in config.VIDEO_EXTENSIONS:
        cap = cv2.VideoCapture(path)
        try:
            if not cap.isOpened():
                return None
            ok, frame = cap.read()
            if not ok or frame is None:
                return None
            h, w = frame.shape[:2]
            scale = min(1.0, max_side / max(h, w, 1))
            if scale < 1.0:
                frame = cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            return frame
        except Exception:
            return None
        finally:
            cap.release()

    try:
        with Image.open(path) as img:
            # JPEG は libjpeg の DCT スケーリングで縮小デコードし、数倍高速化する
            if hasattr(img, "draft"):
                img.draft("RGB", (max_side, max_side))
            img = ImageOps.exif_transpose(img)
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
            return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    except Exception:
        return None
