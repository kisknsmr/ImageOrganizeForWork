"""
PhotoSortX Phase 3 — 分類後フォルダ深掘り × 時間・場所クロス分類サービス。

特徴:
  - 既存の分類フォルダ（例: _AI_ゴルフ）を開き、EXIF 撮影日時 × GPS で「1 回ごとのイベント」に自動分割。
  - 外からエクスプローラーでリネーム・移動されたフォルダでも、開いた瞬間に実ファイルを同期＆リリンク。
  - 各イベントの前後時間帯（＋GPS 距離フィルタ）に撮られた他フォルダ（_AI_食事・料理 / _AI_人物 / 未整理 等）の
    関連写真（ランチ・飲み物・同伴者・動物など）を自動でクロス候補として提案。
  - 任意の無料 OpenStreetMap（Nominatim）逆ジオコーディング（SQLite 永続キャッシュ付き）で
    「2025-05-03_〇〇CC_ゴルフ」のように実際の施設名・地名付きフォルダ名を自動提案。
  - 引き寄せ写真は「移動」と「NTFS ハードリンク（元フォルダにも残しつつ追加容量 0）」を選択可能。
  - すべて move_history に記録し、ワンクリック Undo で安全に元へ戻せる。
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Callable, Literal, Optional

from PIL import Image

from src.config import config
from src.database import DatabaseManager
from src.services.organize_service import sanitize_folder_name
from src.utils import AI_PEOPLE_PREFIX, is_ai_sorted_dirname, is_in_ai_folder

# 200MP 超高解像度スマホ写真も EXIF 読み取りで落とさないよう上限緩和
if Image.MAX_IMAGE_PIXELS is not None and Image.MAX_IMAGE_PIXELS < 500_000_000:
    Image.MAX_IMAGE_PIXELS = 500_000_000

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

logger = logging.getLogger(__name__)

StatusCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int], None]
StopPredicate = Callable[[], bool]
PauseHook = Callable[[], None]

CompanionMode = Literal["hardlink", "move", "copy"]

_FILENAME_DT_RE = re.compile(
    r"(?:^|[^0-9])(199\d|20[0-3]\d)[\-_]?([01]\d)[\-_]?([0-3]\d)[\-_ T]?([0-2]\d)[\-_:]?([0-5]\d)[\-_:]?([0-5]\d)(?:[^0-9]|$)"
)
_FILENAME_DATE_ONLY_RE = re.compile(
    r"(?:^|[^0-9])(199\d|20[0-3]\d)[\-_]([01]\d)[\-_]([0-3]\d)(?:[^0-9]|$)"
)

_NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
_NOMINATIM_UA = "PhotoSortX/3.0 (local-photo-organizer)"


def _parse_filename_timestamp(filename: str) -> Optional[float]:
    """IMG_20250503_081523.jpg 等のファイル名からローカル撮影時刻を推定する。"""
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


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """2 地点の緯度経度から球面距離（km）を計算する。"""
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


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


def _extract_place_from_nominatim(data: dict) -> str:
    """OpenStreetMap Nominatim の応答 JSON から施設名（ゴルフ場等）または地名を短く抽出する。"""
    raw_name = str(data.get("name") or "").strip()
    addr = data.get("address") or {}
    # 明確な施設・レジャー名（ゴルフ場・公園・観光地・ホテル等）を最優先
    for key in ("leisure", "tourism", "resort", "amenity", "club", "sport"):
        v = str(addr.get(key) or "").strip()
        if v and not v.isdigit():
            return sanitize_folder_name(v)[:28]

    if raw_name and not raw_name.isdigit() and len(raw_name) >= 2:
        return sanitize_folder_name(raw_name)[:28]

    # 施設名が無ければ市区町村名へフォールバック
    for key in ("city", "town", "village", "ward", "county", "suburb", "province", "state"):
        v = str(addr.get(key) or "").strip()
        if v:
            return sanitize_folder_name(v)[:24]
    return ""


def _coord_keys(lat: float, lon: float) -> tuple[str, str]:
    return f"{lat:.3f}", f"{lon:.3f}"


def reverse_geocode_point(
    db: DatabaseManager,
    lat: float,
    lon: float,
    allow_online: bool = False,
) -> Optional[str]:
    """GPS 座標からキャッシュ済み（または任意で Nominatim）の地名・施設名を返す。"""
    lk, ok = _coord_keys(lat, lon)
    cached = db.get_cached_geocode(lk, ok)
    if cached is not None:
        return cached or None
    if not allow_online:
        return None

    params = urllib.parse.urlencode(
        {
            "format": "jsonv2",
            "lat": f"{lat:.5f}",
            "lon": f"{lon:.5f}",
            "zoom": "16",
            "accept-language": "ja",
            "addressdetails": "1",
        }
    )
    req = urllib.request.Request(
        f"{_NOMINATIM_URL}?{params}",
        headers={"User-Agent": _NOMINATIM_UA, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        place = _extract_place_from_nominatim(payload)
        raw_disp = str(payload.get("display_name") or "")[:200]
        db.save_cached_geocode(lk, ok, place, raw_disp)
        return place or None
    except Exception as exc:
        logger.warning("reverse_geocode_point failed (%s, %s): %s", lk, ok, exc)
        return None


def run_geocode_events_job(
    db: DatabaseManager,
    points: list[tuple[float, float]],
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
) -> dict:
    """
    未キャッシュの GPS 座標リストについて OpenStreetMap Nominatim から施設名・地名を取得し永続キャッシュする。
    OSM の利用規約（1 req/sec）を遵守して安全に実行する。
    """
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)

    unique_todo: list[tuple[float, float]] = []
    seen: set[tuple[str, str]] = set()
    for lat, lon in points:
        key = _coord_keys(lat, lon)
        if key in seen:
            continue
        seen.add(key)
        if db.get_cached_geocode(key[0], key[1]) is None:
            unique_todo.append((lat, lon))

    total = len(unique_todo)
    if total == 0:
        emit("すべての GPS 地点は場所名キャッシュ済みです")
        return {"resolved": 0, "total": 0, "stopped": False}

    resolved = 0
    stopped = False
    emit(f"GPS から場所名・施設名を取得開始: {total} 地点（OpenStreetMap）")
    prog(0, total)

    for idx, (lat, lon) in enumerate(unique_todo, start=1):
        if stop():
            stopped = True
            break
        place = reverse_geocode_point(db, lat, lon, allow_online=True)
        if place:
            resolved += 1
        prog(idx, total)
        emit(
            f"場所名を取得中: {place or '地名なし'}（{idx} / {total} 地点）"
        )
        if idx < total and not stop():
            time.sleep(1.05)

    if stopped:
        emit(f"場所名取得を中止しました（{resolved} 地点をキャッシュ済み）")
    else:
        emit(f"完了: {resolved} / {total} 地点の場所名を取得しました（次回からは即時表示）")
    return {"resolved": resolved, "total": total, "stopped": stopped}


def list_cross_folders(db: DatabaseManager, include_videos: bool = False) -> list[dict]:
    """深掘り対象となる分類済みフォルダ（カテゴリー別 配下および _AI_* フォルダ）の一覧を返す。"""
    root = db.get_setting("root_path")
    if not root or not os.path.isdir(root):
        return []

    allowed = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
    candidates: list[str] = []
    seen_norm: set[str] = set()

    def _add_dir(p: str) -> None:
        np = os.path.normpath(p)
        key = os.path.normcase(np)
        if key not in seen_norm and os.path.isdir(np):
            seen_norm.add(key)
            candidates.append(np)

    cat_root = os.path.join(os.path.normpath(root), "カテゴリー別")
    if os.path.isdir(cat_root):
        try:
            for name in sorted(os.listdir(cat_root)):
                full = os.path.join(cat_root, name)
                if os.path.isdir(full) and not name.startswith(AI_PEOPLE_PREFIX):
                    _add_dir(full)
        except OSError:
            pass

    try:
        for name in sorted(os.listdir(root)):
            full = os.path.join(root, name)
            if (
                os.path.isdir(full)
                and is_ai_sorted_dirname(name, config.AI_FOLDER_PREFIX)
                and not name.startswith(AI_PEOPLE_PREFIX)
            ):
                _add_dir(full)
    except OSError:
        pass

    result: list[dict] = []
    for folder in candidates:
        file_count = 0
        sub_event_count = 0
        try:
            for entry in os.scandir(folder):
                if entry.is_dir():
                    sub_event_count += 1
                elif entry.is_file():
                    if os.path.splitext(entry.name)[1].lower() in allowed:
                        file_count += 1
        except OSError:
            continue
        raw_name = os.path.basename(folder)
        label = (
            raw_name[len(config.AI_FOLDER_PREFIX) :]
            if raw_name.startswith(config.AI_FOLDER_PREFIX)
            else raw_name
        )
        result.append(
            {
                "name": raw_name,
                "theme_label": label or raw_name,
                "path": folder,
                "file_count": file_count,
                "sub_event_count": sub_event_count,
            }
        )

    result.sort(key=lambda x: (-x["file_count"], x["name"]))
    return result


def _source_label_for_path(path: str, root_path: Optional[str]) -> str:
    """引き寄せ元フォルダを人間向けの短いラベルへ変換する（例: 食事・料理 / 未整理）。"""
    parent = os.path.basename(os.path.dirname(path))
    if parent.startswith(config.AI_FOLDER_PREFIX):
        return parent[len(config.AI_FOLDER_PREFIX) :] or parent
    if root_path:
        try:
            rel = os.path.relpath(os.path.dirname(path), root_path)
            if rel in (".", ""):
                return "ライブラリ直下"
            parts = [p for p in rel.split(os.sep) if p]
            for part in parts:
                if part.startswith(config.AI_FOLDER_PREFIX):
                    return part[len(config.AI_FOLDER_PREFIX) :]
            return parts[-1] if parts else "未整理"
        except ValueError:
            pass
    return parent or "未整理"


def _effective_taken_at(item: dict) -> float:
    if item.get("taken_at") is not None and item["taken_at"] > 0:
        return float(item["taken_at"])
    fn_ts = _parse_filename_timestamp(item.get("filename", ""))
    if fn_ts is not None:
        return fn_ts
    return float(item.get("mtime") or 0.0)


def _format_event_name(date_str: str, theme_name: str, place_name: Optional[str]) -> str:
    clean_theme = sanitize_folder_name(theme_name)
    if place_name:
        clean_place = sanitize_folder_name(place_name)
        if clean_theme and clean_theme in clean_place:
            return f"{date_str}_{clean_place}"
        return f"{date_str}_{clean_place}_{clean_theme}" if clean_theme else f"{date_str}_{clean_place}"
    return f"{date_str}_{clean_theme}" if clean_theme else date_str


def build_cross_events(
    db: DatabaseManager,
    target_folder: str,
    *,
    gap_hours: float = 4.0,
    window_hours: float = 2.0,
    max_distance_km: float = 5.0,
    min_anchor_count: int = 2,
    pull_from_ai_folders: bool = True,
    include_videos: bool = False,
    max_preview_items: int = 8,
) -> dict:
    """
    指定フォルダ（例: _AI_ゴルフ）直下の写真を EXIF 撮影日時×GPS でイベント分割し、
    各イベントの前後時間帯・近傍にある他フォルダの関連写真をクロス候補として返す。
    """
    norm_target = os.path.normpath(target_folder.strip())
    if not norm_target or not os.path.isdir(norm_target):
        raise ValueError("指定されたフォルダが存在しません")

    # 1. 外からリネームされたフォルダでも開いた瞬間に実ファイル同期＆リリンク
    sync_info = db.sync_folder_files_with_relink(norm_target, include_videos=include_videos)

    # 2. ライブラリ全体のファイル＋EXIF を取得し、対象フォルダ直下の未 EXIF 分はその場で即読み取り
    all_items = db.get_files_with_exif_in_scope(include_videos=include_videos)
    target_key = os.path.normcase(norm_target)

    # もし対象フォルダが root_path の外だった場合でも DB から直接拾えるように補完
    anchors_raw: list[dict] = []
    others_raw: list[dict] = []
    for item in all_items:
        p = os.path.normpath(item["path"])
        parent_key = os.path.normcase(os.path.dirname(p))
        if parent_key == target_key:
            anchors_raw.append(item)
        else:
            # 対象フォルダ内の既存サブフォルダ（既にまとめ済み）は引き寄せ対象にしない
            if os.path.normcase(p).startswith(target_key + os.sep):
                continue
            if not pull_from_ai_folders and is_in_ai_folder(p, config.AI_FOLDER_PREFIX):
                continue
            others_raw.append(item)

    # 対象フォルダ直下で EXIF 未取得のものだけ並列で即時読み取り（初回でも正確＆高速）
    need_exif = [it for it in anchors_raw if it.get("taken_source") is None]
    if need_exif:
        workers = max(2, min(8, config.ANALYZE_WORKERS))

        def _read_anchor(it: dict):
            ta, src, lat, lon = extract_exif_datetime_and_gps(it["path"], it["filename"], it["mtime"])
            return it, (it["id"], ta, src, lat, lon)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            extracted = list(pool.map(_read_anchor, need_exif))
        db.save_file_exif_batch([row for _, row in extracted])
        for it, (_fid, ta, src, lat, lon) in extracted:
            it["taken_at"] = ta
            it["taken_source"] = src
            it["lat"] = lat
            it["lon"] = lon

    # 3. アンカー写真を撮影時刻順に並べてイベント分割
    for it in anchors_raw:
        it["_ts"] = _effective_taken_at(it)
    anchors_raw.sort(key=lambda x: x["_ts"])

    gap_sec = max(0.5, float(gap_hours)) * 3600.0
    raw_clusters: list[list[dict]] = []
    for it in anchors_raw:
        if not raw_clusters:
            raw_clusters.append([it])
            continue
        prev_cluster = raw_clusters[-1]
        prev = prev_cluster[-1]
        dt_diff = it["_ts"] - prev["_ts"]
        same_day = (
            datetime.fromtimestamp(it["_ts"]).date() == datetime.fromtimestamp(prev["_ts"]).date()
            if (it["_ts"] > 0 and prev["_ts"] > 0)
            else True
        )
        far_gps = False
        if (
            prev.get("lat") is not None
            and prev.get("lon") is not None
            and it.get("lat") is not None
            and it.get("lon") is not None
        ):
            far_gps = haversine_km(prev["lat"], prev["lon"], it["lat"], it["lon"]) > 15.0

        if dt_diff > gap_sec or (not same_day and dt_diff > 7200.0) or far_gps:
            raw_clusters.append([it])
        else:
            prev_cluster.append(it)

    # min_anchor_count 未満の単発写真は除外カウントへ
    valid_clusters: list[list[dict]] = []
    singletons_count = 0
    for cl in raw_clusters:
        if len(cl) >= min_anchor_count:
            valid_clusters.append(cl)
        else:
            singletons_count += len(cl)

    # テーマ名（_AI_ゴルフ → ゴルフ）
    base_dir_name = os.path.basename(norm_target)
    theme_name = (
        base_dir_name[len(config.AI_FOLDER_PREFIX) :]
        if base_dir_name.startswith(config.AI_FOLDER_PREFIX)
        else base_dir_name
    )

    # 各イベントの時間帯・代表 GPS・キャッシュ済み場所名を算出
    event_metas: list[dict] = []
    uncached_gps_points: list[list[float]] = []
    seen_uncached: set[tuple[str, str]] = set()

    for idx, cl in enumerate(valid_clusters, start=1):
        start_ts = cl[0]["_ts"]
        end_ts = cl[-1]["_ts"]
        start_dt = datetime.fromtimestamp(start_ts) if start_ts > 0 else None
        end_dt = datetime.fromtimestamp(end_ts) if end_ts > 0 else None
        date_str = start_dt.strftime("%Y-%m-%d") if start_dt else "日付不明"

        lats = [it["lat"] for it in cl if it.get("lat") is not None]
        lons = [it["lon"] for it in cl if it.get("lon") is not None]
        med_lat = round(float(statistics.median(lats)), 6) if lats else None
        med_lon = round(float(statistics.median(lons)), 6) if lons else None

        place_name: Optional[str] = None
        if med_lat is not None and med_lon is not None:
            lk, ok = _coord_keys(med_lat, med_lon)
            cached = db.get_cached_geocode(lk, ok)
            if cached is None:
                if (lk, ok) not in seen_uncached:
                    seen_uncached.add((lk, ok))
                    uncached_gps_points.append([med_lat, med_lon])
            elif cached:
                place_name = cached

        event_metas.append(
            {
                "id": f"ev:{date_str}:{idx}",
                "date_str": date_str,
                "start_ts": start_ts,
                "end_ts": end_ts,
                "start_iso": start_dt.isoformat(timespec="minutes") if start_dt else None,
                "end_iso": end_dt.isoformat(timespec="minutes") if end_dt else None,
                "lat": med_lat,
                "lon": med_lon,
                "place_name": place_name,
                "suggested_name": _format_event_name(date_str, theme_name, place_name),
                "anchors": cl,
                "companions": [],
            }
        )

    # 4. 他フォルダ（_AI_食事・料理 / _AI_人物 / 未整理 等）から前後時間帯＋GPS 近傍の関連写真をクロス検索
    root_path = db.get_setting("root_path")
    win_sec = max(0.0, float(window_hours)) * 3600.0
    if event_metas and win_sec >= 0:
        for cand in others_raw:
            ts = _effective_taken_at(cand)
            if ts <= 0:
                continue
            cand_date = datetime.fromtimestamp(ts).date()
            best_ev = None
            best_dist = float("inf")
            for ev in event_metas:
                lo = ev["start_ts"] - win_sec
                hi = ev["end_ts"] + win_sec
                if ts < lo or ts > hi:
                    continue
                # 深夜またぎの誤混入を抑えるため、イベント開始〜終了日と同日（または前後1時間以内）に限定
                ev_start_date = datetime.fromtimestamp(ev["start_ts"]).date()
                ev_end_date = datetime.fromtimestamp(ev["end_ts"]).date()
                if not (ev_start_date <= cand_date <= ev_end_date):
                    time_gap = min(abs(ts - ev["start_ts"]), abs(ts - ev["end_ts"]))
                    if time_gap > 3600.0:
                        continue

                # 両方に GPS があれば距離フィルタで自宅等の別場所写真を弾く
                if (
                    ev["lat"] is not None
                    and ev["lon"] is not None
                    and cand.get("lat") is not None
                    and cand.get("lon") is not None
                ):
                    dist_km = haversine_km(ev["lat"], ev["lon"], cand["lat"], cand["lon"])
                    if dist_km > max_distance_km:
                        continue

                # イベント中央からの時間距離が最も近いイベントに割り当て
                if ev["start_ts"] <= ts <= ev["end_ts"]:
                    t_dist = 0.0
                else:
                    t_dist = min(abs(ts - ev["start_ts"]), abs(ts - ev["end_ts"]))
                if t_dist < best_dist:
                    best_dist = t_dist
                    best_ev = ev

            if best_ev is not None:
                cand["_ts"] = ts
                cand["_source_label"] = _source_label_for_path(cand["path"], root_path)
                best_ev["companions"].append(cand)

    # 5. 新しいイベント順に整形して返却
    event_metas.sort(key=lambda e: e["start_ts"], reverse=True)
    events_out: list[dict] = []
    for ev in event_metas:
        anchors = ev["anchors"]
        companions = sorted(ev["companions"], key=lambda c: c["_ts"])
        src_counts = Counter(c["_source_label"] for c in companions)
        breakdown = [{"source": k, "count": v} for k, v in src_counts.most_common()]

        events_out.append(
            {
                "id": ev["id"],
                "suggested_name": ev["suggested_name"],
                "date": ev["date_str"],
                "start_time": ev["start_iso"],
                "end_time": ev["end_iso"],
                "lat": ev["lat"],
                "lon": ev["lon"],
                "place_name": ev["place_name"],
                "anchor_count": len(anchors),
                "companion_count": len(companions),
                "anchor_file_ids": [a["id"] for a in anchors],
                "companion_file_ids": [c["id"] for c in companions],
                "companion_breakdown": breakdown,
                "anchor_items": [
                    {
                        "id": a["id"],
                        "filename": a["filename"],
                        "path": a["path"],
                        "taken_at": datetime.fromtimestamp(a["_ts"]).strftime("%H:%M")
                        if a["_ts"] > 0
                        else "",
                    }
                    for a in anchors[:max_preview_items]
                ],
                "companion_items": [
                    {
                        "id": c["id"],
                        "filename": c["filename"],
                        "path": c["path"],
                        "source": c["_source_label"],
                        "taken_at": datetime.fromtimestamp(c["_ts"]).strftime("%H:%M")
                        if c["_ts"] > 0
                        else "",
                    }
                    for c in companions[:max_preview_items]
                ],
            }
        )

    exif_stats = db.get_exif_scan_stats(include_videos=include_videos)
    return {
        "target_folder": norm_target,
        "theme_name": theme_name,
        "sync_info": sync_info,
        "exif_stats": exif_stats,
        "anchor_total": len(anchors_raw),
        "singletons_count": singletons_count,
        "uncached_gps_points": uncached_gps_points,
        "events": events_out,
    }


def _unique_dest_path(folder: str, filename: str) -> str:
    base, ext = os.path.splitext(filename)
    for n in range(1, 1000):
        cand = os.path.join(folder, f"{base}_{n}{ext}")
        if not os.path.exists(cand):
            return cand
    return os.path.join(folder, f"{base}_{int(time.time())}{ext}")


def apply_cross_events(
    db: DatabaseManager,
    target_folder: str,
    events: list[dict],
    *,
    companion_mode: CompanionMode = "hardlink",
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """
    選択されたイベントごとに `<target_folder>/<イベント名>/` を作成し、
      - 本体写真（anchor_file_ids）を移動
      - 引き寄せ写真（companion_file_ids）を指定モード（hardlink / move / copy）で合流
    すべて move_history に記録するためワンクリック Undo で安全に元へ戻せる。
    """
    root = os.path.normpath(target_folder.strip())
    if not root or not os.path.isdir(root):
        raise ValueError("対象フォルダが存在しません")

    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    valid_events = [
        ev for ev in events if ev.get("anchor_file_ids") or ev.get("companion_file_ids")
    ]
    total_events = len(valid_events)
    total_ops = sum(
        len(ev.get("anchor_file_ids", [])) + len(ev.get("companion_file_ids", []))
        for ev in valid_events
    )

    batch_id = uuid.uuid4().hex[:12]
    moved_anchors = 0
    companion_linked = 0
    companion_copied = 0
    companion_moved = 0
    skipped = 0
    failed_ids: list[int] = []
    folders_out: list[dict] = []
    history_rows: list[tuple[int, str, str, str]] = []
    processed = 0
    stopped = False
    last_emit_ts = 0.0

    emit(f"イベントまとめを開始: {total_events} イベント（計 {total_ops:,} 件）")
    prog(0, total_ops)

    for ev_idx, ev in enumerate(valid_events, start=1):
        pause_wait()
        if stop():
            stopped = True
            break

        folder_name = sanitize_folder_name(str(ev.get("name", "")).strip() or "イベント")
        dest_dir = os.path.join(root, folder_name)
        anchor_ids = [int(fid) for fid in ev.get("anchor_file_ids", [])]
        companion_ids = [int(fid) for fid in ev.get("companion_file_ids", [])]

        emit(f"まとめ中: {folder_name}（{ev_idx}/{total_events} · {processed:,} / {total_ops:,} 件）")
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except OSError as exc:
            logger.error("apply_cross_events mkdir failed %s: %s", dest_dir, exc)
            failed_ids.extend(anchor_ids)
            failed_ids.extend(companion_ids)
            processed += len(anchor_ids) + len(companion_ids)
            prog(processed, total_ops)
            folders_out.append({"name": folder_name, "path": dest_dir, "count": 0, "error": str(exc)})
            continue

        ev_ok = 0
        # 1. 本体（アンカー）を移動
        for fid in anchor_ids:
            pause_wait()
            if stop():
                stopped = True
                break
            row = db.get_file_by_id(fid)
            if not row or row.get("status") == "trash":
                failed_ids.append(fid)
                processed += 1
                prog(processed, total_ops)
                continue
            src = row["path"]
            filename = row.get("filename") or os.path.basename(src)
            dest_path = db.move_file_returning_dest(fid, src, dest_dir)
            if dest_path is None:
                failed_ids.append(fid)
            else:
                moved_anchors += 1
                ev_ok += 1
                if os.path.abspath(src) != os.path.abspath(dest_path):
                    history_rows.append((fid, src, dest_path, folder_name))
            processed += 1
            prog(processed, total_ops)
            now = time.monotonic()
            if (now - last_emit_ts) >= 0.08 or processed == total_ops:
                last_emit_ts = now
                emit(f"まとめ中: {folder_name} · {filename}（{processed:,} / {total_ops:,} 件）")

        # 2. 引き寄せ（コンパニオン）をモードに応じて合流
        if not stopped:
            for fid in companion_ids:
                pause_wait()
                if stop():
                    stopped = True
                    break
                row = db.get_file_by_id(fid)
                if not row or row.get("status") == "trash":
                    failed_ids.append(fid)
                    processed += 1
                    prog(processed, total_ops)
                    continue
                src = row["path"]
                if not src or not os.path.exists(src):
                    failed_ids.append(fid)
                    processed += 1
                    prog(processed, total_ops)
                    continue
                filename = row.get("filename") or os.path.basename(src)

                if companion_mode == "move":
                    dest_path = db.move_file_returning_dest(fid, src, dest_dir)
                    if dest_path is None:
                        failed_ids.append(fid)
                    else:
                        companion_moved += 1
                        ev_ok += 1
                        if os.path.abspath(src) != os.path.abspath(dest_path):
                            history_rows.append((fid, src, dest_path, folder_name))
                else:
                    candidate = os.path.join(dest_dir, os.path.basename(src))
                    already = False
                    if os.path.exists(candidate):
                        try:
                            if os.path.samefile(src, candidate):
                                skipped += 1
                                already = True
                        except OSError:
                            pass
                        if not already:
                            candidate = _unique_dest_path(dest_dir, os.path.basename(src))
                    if not already:
                        if companion_mode == "hardlink":
                            try:
                                os.link(src, candidate)
                                companion_linked += 1
                                ev_ok += 1
                                history_rows.append((fid, "__LINK__", candidate, folder_name))
                            except OSError:
                                try:
                                    shutil.copy2(src, candidate)
                                    companion_copied += 1
                                    ev_ok += 1
                                    history_rows.append((fid, "__LINK__", candidate, folder_name))
                                except OSError:
                                    failed_ids.append(fid)
                        else:
                            try:
                                shutil.copy2(src, candidate)
                                companion_copied += 1
                                ev_ok += 1
                                history_rows.append((fid, "__LINK__", candidate, folder_name))
                            except OSError:
                                failed_ids.append(fid)

                processed += 1
                prog(processed, total_ops)
                now = time.monotonic()
                if (now - last_emit_ts) >= 0.08 or processed == total_ops:
                    last_emit_ts = now
                    emit(f"引き寄せ中: {folder_name} · {filename}（{processed:,} / {total_ops:,} 件）")

        folders_out.append({"name": folder_name, "path": dest_dir, "count": ev_ok})
        if stopped:
            break

    if history_rows:
        db.record_move_history(batch_id, history_rows)

    prog(processed, total_ops)
    parts: list[str] = []
    if moved_anchors:
        parts.append(f"本体移動 {moved_anchors:,} 件")
    if companion_linked:
        parts.append(f"引き寄せリンク {companion_linked:,} 件")
    if companion_moved:
        parts.append(f"引き寄せ移動 {companion_moved:,} 件")
    if companion_copied:
        parts.append(f"引き寄せコピー {companion_copied:,} 件")
    detail = " / ".join(parts) if parts else "0 件"
    if stopped:
        emit(f"イベントまとめを中止しました（途中まで: {detail} · Undo可）")
    else:
        emit(f"完了: {len(folders_out)} イベントフォルダを作成しました（{detail} · Undo可）")

    return {
        "batch_id": batch_id if history_rows else None,
        "moved_anchors": moved_anchors,
        "companion_linked": companion_linked,
        "companion_moved": companion_moved,
        "companion_copied": companion_copied,
        "skipped": skipped,
        "failed_ids": failed_ids,
        "folders": folders_out,
        "stopped": stopped,
    }
