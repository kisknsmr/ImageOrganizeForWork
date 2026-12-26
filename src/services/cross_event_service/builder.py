"""クロス分類: 撮影日時と場所から「1回ごとのイベント」と引き寄せ候補を組み立てる。"""
from __future__ import annotations

import logging
import os
import statistics
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Optional

from src.config import config
from src.database import DatabaseManager
from src.services.organize_service import sanitize_folder_name
from src.utils import USER_FOLDER_PREFIX, is_in_ai_folder, strip_folder_mark

from .exif import (
    _parse_filename_timestamp,
    extract_exif_datetime_and_gps,
)
from .folders import (
    _source_label_for_path,
)
from .geocode import (
    _coord_keys,
    haversine_km,
)

logger = logging.getLogger(__name__)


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
    pull_source: str = "all",
    include_videos: bool = False,
    max_preview_items: int = 8,
) -> dict:
    """
    指定フォルダ（_AI_ゴルフ等の分類済みフォルダ、または未分類の通常フォルダ）直下の写真を
    EXIF 撮影日時×GPS でイベント分割し、各イベントの前後時間帯・近傍にある他フォルダ
    （AI 未分類の画像および他 _AI_ フォルダ）の関連写真をクロス候補として返す。

    pull_source:
      - "all"      : 未分類 + 他 _AI_ フォルダすべて（既定）
      - "unsorted" : AI 未分類の画像のみ
      - "ai_only"  : 他 _AI_ フォルダのみ

    gap_hours が 24 以上のときは「1 日ごと」。同じ日の写真は、時間や場所が離れていても 1 つにまとめる。
    window_hours が 24 以上のときは日単位。24 なら前の日の 0 時から次の日の終わりまでを候補にする。
    """
    norm_target = os.path.normpath(target_folder.strip())
    if not norm_target or not os.path.isdir(norm_target):
        raise ValueError("指定されたフォルダが存在しません")

    effective_source = pull_source if pull_source in ("all", "unsorted", "ai_only") else "all"
    if effective_source == "all" and not pull_from_ai_folders:
        effective_source = "unsorted"

    # 1. 外からリネームされたフォルダでも開いた瞬間に実ファイル同期＆リリンク
    sync_info = db.sync_folder_files_with_relink(norm_target, include_videos=include_videos)

    # 2. ライブラリ全体のファイル＋EXIF を取得し、対象フォルダ直下の未 EXIF 分はその場で即読み取り
    all_items = db.get_files_with_exif_in_scope(include_videos=include_videos)
    target_key = os.path.normcase(norm_target)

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
            # 自分で作ったフォルダ（_MY_）の写真は、人が決めた置き場所なので引き寄せない
            if is_in_ai_folder(p, USER_FOLDER_PREFIX):
                continue
            in_ai = is_in_ai_folder(p, config.AI_FOLDER_PREFIX)
            if effective_source == "unsorted" and in_ai:
                continue
            if effective_source == "ai_only" and not in_ai:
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
    by_day = gap_hours >= 24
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

        if by_day:
            split = not same_day
        else:
            split = dt_diff > gap_sec or (not same_day and dt_diff > 7200.0) or far_gps
        if split:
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
    theme_name = strip_folder_mark(os.path.basename(norm_target))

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

    # 4. 他フォルダ（AI 未分類 / 他 _AI_ フォルダ 等）から前後時間帯＋GPS 近傍の関連写真をクロス検索
    # 未分類写真など EXIF 未取得の候補のうち、イベント前後 ±36 時間（粗推定）に入るものは
    # その場でオンデマンド EXIF 読み取りして、未分類写真の引き寄せ漏れを防ぐ。
    root_path = db.get_setting("root_path")
    win_sec = max(0.0, float(window_hours)) * 3600.0
    window_days = int(window_hours // 24)
    if event_metas and win_sec >= 0:
        coarse_pad = max(win_sec + 24.0 * 3600.0, 36.0 * 3600.0)
        unscanned_near: list[dict] = []
        for cand in others_raw:
            if cand.get("taken_source") is not None:
                continue
            rough_ts = _effective_taken_at(cand)
            if rough_ts <= 0:
                continue
            if any(ev["start_ts"] - coarse_pad <= rough_ts <= ev["end_ts"] + coarse_pad for ev in event_metas):
                unscanned_near.append(cand)
                if len(unscanned_near) >= 800:
                    break
        if unscanned_near:
            workers = max(2, min(8, config.ANALYZE_WORKERS))

            def _read_cand(it: dict):
                ta, src, lat, lon = extract_exif_datetime_and_gps(it["path"], it["filename"], it["mtime"])
                return it, (it["id"], ta, src, lat, lon)

            with ThreadPoolExecutor(max_workers=workers) as pool:
                extracted_cands = list(pool.map(_read_cand, unscanned_near))
            db.save_file_exif_batch([row for _, row in extracted_cands])
            for it, (_fid, ta, src, lat, lon) in extracted_cands:
                it["taken_at"] = ta
                it["taken_source"] = src
                it["lat"] = lat
                it["lon"] = lon

        for cand in others_raw:
            ts = _effective_taken_at(cand)
            if ts <= 0:
                continue
            cand_date = datetime.fromtimestamp(ts).date()
            best_ev = None
            best_dist = float("inf")
            for ev in event_metas:
                ev_start_date = datetime.fromtimestamp(ev["start_ts"]).date()
                ev_end_date = datetime.fromtimestamp(ev["end_ts"]).date()
                if window_days:
                    if (ev_start_date - cand_date).days > window_days or (cand_date - ev_end_date).days > window_days:
                        continue
                elif ts < ev["start_ts"] - win_sec or ts > ev["end_ts"] + win_sec:
                    continue
                # 深夜またぎの誤混入を抑えるため、イベント開始〜終了日と同日（または前後1時間以内）に限定
                elif not (ev_start_date <= cand_date <= ev_end_date):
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
