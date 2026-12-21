"""クロス分類: EXIF（撮影日時・GPS）の読み取りと、全写真の EXIF キャッシュを作るジョブ。"""
from __future__ import annotations

import logging
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Optional

from PIL import Image

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate

logger = logging.getLogger(__name__)


_FILENAME_DT_RE = re.compile(
    r"(?:^|[^0-9])(199\d|20[0-3]\d)[\-_]?([01]\d)[\-_]?([0-3]\d)[\-_ T]?([0-2]\d)[\-_:]?([0-5]\d)[\-_:]?([0-5]\d)(?:[^0-9]|$)"
)


_FILENAME_DATE_ONLY_RE = re.compile(
    r"(?:^|[^0-9])(199\d|20[0-3]\d)[\-_]([01]\d)[\-_]([0-3]\d)(?:[^0-9]|$)"
)

# Android / LINE / Googleフォト等で多い 13桁ミリ秒 / 10桁秒 Unix タイムスタンプファイル名
_FILENAME_UNIX_MS_RE = re.compile(r"(?:^|[^0-9])(1[0-9]{12})(?:[^0-9]|$)")
_FILENAME_UNIX_SEC_RE = re.compile(r"(?:^|[^0-9])(1[0-9]{9})(?:[^0-9]|$)")
_MIN_VALID_TS = 946684800.0   # 2000-01-01
_MAX_VALID_TS = 2051222400.0  # 2035-01-01


def _parse_filename_timestamp(filename: str) -> Optional[float]:
    """IMG_20250503_081523.jpg や 1759330488774.jpg 等からローカル撮影時刻を推定する。"""
    if not filename:
        return None
    m = _FILENAME_DT_RE.search(filename)
    if m:
        try:
            y, mo, d, hh, mm, ss = (int(g) for g in m.groups())
            dt = datetime(y, mo, d, hh, mm, ss)
            return dt.timestamp()
        except ValueError:
            pass
    m2 = _FILENAME_DATE_ONLY_RE.search(filename)
    if m2:
        try:
            y, mo, d = (int(g) for g in m2.groups())
            return datetime(y, mo, d, 12, 0, 0).timestamp()
        except ValueError:
            pass
    m3 = _FILENAME_UNIX_MS_RE.search(filename)
    if m3:
        ts = int(m3.group(1)) / 1000.0
        if _MIN_VALID_TS <= ts <= _MAX_VALID_TS:
            return ts
    m4 = _FILENAME_UNIX_SEC_RE.search(filename)
    if m4:
        ts = float(int(m4.group(1)))
        if _MIN_VALID_TS <= ts <= _MAX_VALID_TS:
            return ts
    return None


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


def extract_exif_datetime_and_gps(
    path: str,
    filename: str = "",
    mtime: float = 0.0,
) -> tuple[float, str, Optional[float], Optional[float]]:
    """
    画像ヘッダー（EXIF のみ・ピクセル未デコード）から撮影日時と GPS 座標を高速抽出する。
    戻り値: (taken_at_unix, source['exif'|'filename'|'mtime'], lat, lon)
    """
    taken_at: Optional[float] = None
    source = "mtime"
    lat: Optional[float] = None
    lon: Optional[float] = None

    ext = os.path.splitext(path)[1].lower() if path else ""
    if path and ext in config.IMAGE_EXTENSIONS and os.path.isfile(path):
        try:
            with Image.open(path) as img:
                exif = img.getexif()
                if exif:
                    exif_ifd = None
                    try:
                        exif_ifd = exif.get_ifd(0x8769)
                    except Exception:
                        exif_ifd = None

                    raw_dt = None
                    if exif_ifd:
                        raw_dt = exif_ifd.get(36867) or exif_ifd.get(36868)
                    if not raw_dt:
                        raw_dt = exif.get(36867) or exif.get(306)
                    if raw_dt:
                        s = str(raw_dt).strip().replace("\x00", "")
                        for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
                            try:
                                taken_at = datetime.strptime(s[:19], fmt).timestamp()
                                source = "exif"
                                break
                            except ValueError:
                                continue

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
                            lat = round(lat_v, 6)
                            lon = round(lon_v, 6)
        except Exception:
            pass

    if taken_at is None:
        fn_ts = _parse_filename_timestamp(filename or os.path.basename(path or ""))
        if fn_ts is not None:
            taken_at = fn_ts
            source = "filename"

    if taken_at is None:
        if mtime and mtime > 0:
            taken_at = float(mtime)
        elif path and os.path.exists(path):
            try:
                taken_at = float(os.path.getmtime(path))
            except OSError:
                taken_at = 0.0
        else:
            taken_at = 0.0
        source = "mtime"

    return taken_at, source, lat, lon


def run_exif_scan_job(
    db: DatabaseManager,
    batch_size: int = 200,
    include_videos: bool = False,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """未取得ファイルの EXIF 撮影日時・GPS を並列抽出し file_exif へキャッシュする。"""
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    stats0 = db.get_exif_scan_stats(include_videos=include_videos)
    total_pending = stats0["pending"]
    if total_pending == 0:
        emit(f"EXIF 撮影日時・GPS は全 {stats0['scanned']:,} 件取得済みです")
        return {
            "scanned": 0,
            "with_gps": stats0["with_gps"],
            "total": stats0["total"],
            "stopped": False,
        }

    workers = max(2, min(8, config.ANALYZE_WORKERS))
    processed = 0
    gps_found = 0
    stopped = False
    cursor_id = 0

    emit(f"撮影日時・GPS (EXIF) を取得開始: 対象 {total_pending:,} 件")
    prog(0, total_pending)

    def _work(item: tuple[int, str, str, str, float]):
        fid, path, fname, _ext, mtime = item
        taken_at, src, lat, lon = extract_exif_datetime_and_gps(path, fname, mtime)
        return (fid, taken_at, src, lat, lon)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            pause_wait()
            if stop():
                stopped = True
                break

            batch = db.get_files_needing_exif(
                limit=batch_size, after_id=cursor_id, include_videos=include_videos
            )
            if not batch:
                break
            cursor_id = batch[-1][0]

            rows = list(pool.map(_work, batch))
            db.save_file_exif_batch(rows)
            gps_found += sum(1 for r in rows if r[3] is not None)
            processed += len(rows)
            prog(min(processed, total_pending), total_pending)
            emit(
                f"撮影日時・GPS を読み取り中: {min(processed, total_pending):,} / {total_pending:,} 件"
                f"（GPS あり {gps_found:,} 件）"
            )

    if stopped:
        emit(f"中止しました（{processed:,} 件の EXIF を保存済み）")
    else:
        emit(f"完了: {processed:,} 件の撮影日時・GPS を取得しました（GPS あり {gps_found:,} 件）")

    return {
        "scanned": processed,
        "with_gps": gps_found,
        "total": stats0["total"],
        "stopped": stopped,
    }
