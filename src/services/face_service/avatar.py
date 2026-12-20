"""人物（顔）: 人物カードに表示する顔アイコン画像の切り出し。"""
from __future__ import annotations

import io
import logging
import os
from typing import Optional

import cv2
from PIL import Image, ImageOps

from src.config import config
from src.database import DatabaseManager

logger = logging.getLogger(__name__)


def crop_face_avatar_bytes(db: DatabaseManager, face_id: int, size: int = 192) -> Optional[bytes]:
    """指定された face_id の顔周辺（35% 余白付き正方形）を JPEG で切り抜いて返す。"""
    face = db.get_face_by_id(face_id)
    if not face:
        return None
    path = face["path"]
    if not path or not os.path.exists(path):
        return None

    ext = (face.get("extension") or os.path.splitext(path)[1]).lower()
    pil_img: Optional[Image.Image] = None
    try:
        if ext in config.VIDEO_EXTENSIONS:
            cap = cv2.VideoCapture(path)
            try:
                if cap.isOpened():
                    ok, frame = cap.read()
                    if ok and frame is not None:
                        pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            finally:
                cap.release()
        else:
            with Image.open(path) as im:
                pil_img = ImageOps.exif_transpose(im).convert("RGB")
    except Exception:
        return None

    if pil_img is None:
        return None

    w, h = pil_img.size
    fx = face["bbox_x"] * w
    fy = face["bbox_y"] * h
    fw = face["bbox_w"] * w
    fh = face["bbox_h"] * h

    # 顔の中心から正方形 + 35% パディングで切り抜く
    cx = fx + fw / 2.0
    cy = fy + fh / 2.0
    side = max(fw, fh) * 1.7
    left = max(0, int(round(cx - side / 2.0)))
    top = max(0, int(round(cy - side / 2.0)))
    right = min(w, int(round(cx + side / 2.0)))
    bottom = min(h, int(round(cy + side / 2.0)))
    if right <= left or bottom <= top:
        return None

    cropped = pil_img.crop((left, top, right, bottom))
    cropped.thumbnail((size, size), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    cropped.save(buf, format="JPEG", quality=86, optimize=True)
    return buf.getvalue()
