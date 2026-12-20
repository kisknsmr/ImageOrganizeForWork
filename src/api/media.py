"""API 用の画像まわりの道具: プレビュー・サムネイルの作成と寸法の取得。"""
from __future__ import annotations

import io
import os
from typing import Optional

import cv2
from fastapi import HTTPException
from PIL import Image, ImageOps

from ..config import config


def _image_preview_bytes(path: str, max_size: int = 1920) -> bytes:
    if not config.validate_path(path) or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="file not found")

    ext = os.path.splitext(path)[1].lower()
    if ext in config.VIDEO_EXTENSIONS:
        return _video_preview_bytes(path, max_size)

    try:
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=88, optimize=True)
            return buf.getvalue()
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"preview generation failed: {exc}") from exc


def _video_preview_bytes(path: str, max_size: int) -> bytes:
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            raise HTTPException(status_code=422, detail="video open failed")
        ok, frame = cap.read()
        if not ok or frame is None:
            raise HTTPException(status_code=422, detail="video frame read failed")
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame)
        img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85, optimize=True)
        return buf.getvalue()
    finally:
        cap.release()


#: サムネイルは内容から決まるので、ある程度キャッシュさせて再取得を減らす。
_THUMB_CACHE_HEADERS = {"Cache-Control": "private, max-age=3600"}


def _is_too_small(blob: bytes) -> bool:
    """
    保存済みサムネイルが Web UI の表示サイズに足りないか。

    PyQt 版や以前の解析は 120px で保存していたため、サイズスライダを上げると
    そういった画像だけ甘く見える。判定は JPEG ヘッダのみの読み取りで、
    画素のデコードは発生しない。
    """
    try:
        with Image.open(io.BytesIO(blob)) as img:
            return max(img.size) < config.WEB_THUMBNAIL_SIZE * 0.9
    except Exception:
        return False


#: EXIF Orientation タグ。5〜8 は 90/270 度回転を含むので幅と高さが入れ替わる
_EXIF_ORIENTATION_TAG = 0x0112


_EXIF_SWAPPED_ORIENTATIONS = {5, 6, 7, 8}


def _image_dimensions(path: str) -> tuple[Optional[int], Optional[int]]:
    """
    表示されるときの寸法を返す。

    サムネイルやプレビューは exif_transpose で回転を反映してから作っている。
    ここで生の値をそのまま返すと、縦位置で撮った写真の寸法が実際の見え方と
    縦横逆になる。EXIF の Orientation を見て入れ替える
    （タグの読み取りだけなので画素のデコードは発生しない）。
    """
    try:
        with Image.open(path) as img:
            width, height = img.width, img.height
            try:
                orientation = img.getexif().get(_EXIF_ORIENTATION_TAG)
            except Exception:
                orientation = None
            if orientation in _EXIF_SWAPPED_ORIENTATIONS:
                width, height = height, width
            return width, height
    except Exception:
        # 画像として開けないものは寸法なしで返す（エラーにはしない）
        return None, None


def _video_dimensions(path: str) -> tuple[Optional[int], Optional[int]]:
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            return None, None
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None
        return width, height
    except Exception:
        return None, None
    finally:
        cap.release()
