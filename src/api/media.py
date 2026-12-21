"""API 用の画像まわりの道具: プレビュー・サムネイルの作成と寸法・EXIF 詳細の取得。"""
from __future__ import annotations

import io
import math
import os
from datetime import datetime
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


def _rational_to_float(val) -> Optional[float]:
    try:
        if isinstance(val, tuple) and len(val) == 2:
            num, den = float(val[0]), float(val[1])
            return num / den if den != 0 else None
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return None


def _dms_to_decimal(dms, ref: str) -> Optional[float]:
    try:
        if not dms or len(dms) < 3:
            return None
        d = _rational_to_float(dms[0])
        m = _rational_to_float(dms[1])
        s = _rational_to_float(dms[2])
        if d is None or m is None or s is None:
            return None
        dec = d + m / 60.0 + s / 3600.0
        if str(ref).upper().startswith(("S", "W")):
            dec = -dec
        return dec
    except Exception:
        return None


def _clean_exif_str(val) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, bytes):
        try:
            s = val.decode("utf-8", errors="ignore")
        except Exception:
            return None
    else:
        s = str(val)
    s = s.replace("\x00", "").strip()
    return s or None


def _format_shutter(val) -> Optional[str]:
    sec = _rational_to_float(val)
    if sec is None or sec <= 0:
        return None
    if sec >= 1.0:
        return f"{sec:.1f}s" if abs(sec - round(sec)) > 0.05 else f"{int(round(sec))}s"
    denom = round(1.0 / sec)
    return f"1/{denom}s" if denom > 0 else f"{sec:.3f}s"


def _format_aperture(val) -> Optional[str]:
    fnum = _rational_to_float(val)
    if fnum is None or fnum <= 0:
        return None
    return f"f/{fnum:.1f}" if abs(fnum - round(fnum)) > 0.05 else f"f/{int(round(fnum))}"


def _format_focal(val) -> Optional[str]:
    mm = _rational_to_float(val)
    if mm is None or mm <= 0:
        return None
    return f"{int(round(mm))}mm" if abs(mm - round(mm)) < 0.1 else f"{mm:.1f}mm"


def _image_dimensions_and_exif(path: str) -> dict:
    """
    画像の表示寸法と詳細 EXIF（撮影日時・カメラ・レンズ・露出・GPS）を
    ヘッダー読み取りのみ（画素デコードなし）で高速取得する。
    """
    out: dict = {
        "width": None,
        "height": None,
        "taken_at": None,
        "camera": None,
        "lens": None,
        "focal_length": None,
        "aperture": None,
        "shutter_speed": None,
        "iso": None,
        "lat": None,
        "lon": None,
    }
    try:
        with Image.open(path) as img:
            width, height = img.width, img.height
            exif = None
            try:
                exif = img.getexif()
            except Exception:
                exif = None

            orientation = exif.get(_EXIF_ORIENTATION_TAG) if exif else None
            if orientation in _EXIF_SWAPPED_ORIENTATIONS:
                width, height = height, width
            out["width"], out["height"] = width, height

            if not exif:
                return out

            # カメラメーカー / モデル（Make が Model の先頭に含まれていれば重複させない）
            make = _clean_exif_str(exif.get(271))
            model = _clean_exif_str(exif.get(272))
            if make and model:
                out["camera"] = model if model.lower().startswith(make.lower()) else f"{make} {model}"
            else:
                out["camera"] = model or make

            exif_ifd = None
            try:
                exif_ifd = exif.get_ifd(0x8769)
            except Exception:
                exif_ifd = None

            # 撮影日時
            raw_dt = None
            if exif_ifd:
                raw_dt = exif_ifd.get(36867) or exif_ifd.get(36868)
            if not raw_dt:
                raw_dt = exif.get(36867) or exif.get(306)
            dt_str = _clean_exif_str(raw_dt)
            if dt_str:
                for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
                    try:
                        out["taken_at"] = datetime.strptime(dt_str[:19], fmt).timestamp()
                        break
                    except ValueError:
                        continue

            if exif_ifd:
                out["lens"] = _clean_exif_str(exif_ifd.get(42036))
                out["aperture"] = _format_aperture(exif_ifd.get(33437))
                out["shutter_speed"] = _format_shutter(exif_ifd.get(33434))
                out["focal_length"] = _format_focal(exif_ifd.get(37386))
                iso_val = exif_ifd.get(34855) or exif_ifd.get(34867)
                if isinstance(iso_val, (tuple, list)) and iso_val:
                    iso_val = iso_val[0]
                try:
                    if iso_val is not None and int(iso_val) > 0:
                        out["iso"] = int(iso_val)
                except (TypeError, ValueError):
                    pass

            # GPS 緯度・経度
            gps_ifd = None
            try:
                gps_ifd = exif.get_ifd(0x8825)
            except Exception:
                gps_ifd = None
            if gps_ifd:
                lat_v = _dms_to_decimal(gps_ifd.get(2), gps_ifd.get(1, "N"))
                lon_v = _dms_to_decimal(gps_ifd.get(4), gps_ifd.get(3, "E"))
                if (
                    lat_v is not None
                    and lon_v is not None
                    and -90.0 <= lat_v <= 90.0
                    and -180.0 <= lon_v <= 180.0
                    and not (abs(lat_v) < 1e-4 and abs(lon_v) < 1e-4)
                ):
                    out["lat"] = round(lat_v, 6)
                    out["lon"] = round(lon_v, 6)
    except Exception:
        pass
    return out


def _image_dimensions(path: str) -> tuple[Optional[int], Optional[int]]:
    """
    表示されるときの寸法を返す。

    サムネイルやプレビューは exif_transpose で回転を反映してから作っている。
    ここで生の値をそのまま返すと、縦位置で撮った写真の寸法が実際の見え方と
    縦横逆になる。EXIF の Orientation を見て入れ替える
    （タグの読み取りだけなので画素のデコードは発生しない）。
    """
    meta = _image_dimensions_and_exif(path)
    return meta["width"], meta["height"]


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
