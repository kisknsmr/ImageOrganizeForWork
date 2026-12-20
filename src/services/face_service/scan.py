"""人物（顔）: 写真から顔を検出して特徴ベクトルを保存するスキャンジョブ。"""
from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate

from .clustering import cluster_faces
from .models import (
    DEFAULT_DET_SCORE,
    DEFAULT_SIMILARITY_THRESHOLD,
    DETECT_MAX_SIDE,
    FACE_MODEL_ID,
    MIN_FACE_PX,
    _models,
)

logger = logging.getLogger(__name__)


def _load_bgr_for_face(path: str, extension: str) -> Optional[np.ndarray]:
    """画像を EXIF 回転反映済み BGR (長辺最大 640px) で読み込む。"""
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
            scale = min(1.0, DETECT_MAX_SIDE / max(h, w, 1))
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
                img.draft("RGB", (DETECT_MAX_SIDE, DETECT_MAX_SIDE))
            img = ImageOps.exif_transpose(img)
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.thumbnail((DETECT_MAX_SIDE, DETECT_MAX_SIDE), Image.Resampling.BILINEAR)
            return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    except Exception:
        return None


def _detect_faces_single(
    fid: int,
    path: str,
    extension: str,
) -> tuple[int, list[tuple[int, float, float, float, float, float, bytes]]]:
    """1ファイルから顔を検出し、正規化 bbox と 128次元 L2 正規化特徴量を返す。"""
    bgr = _load_bgr_for_face(path, extension)
    if bgr is None:
        return fid, []
    h, w = bgr.shape[:2]
    if h < MIN_FACE_PX or w < MIN_FACE_PX:
        return fid, []

    det, rec = _models.get_thread_models()
    det.setInputSize((w, h))
    _, raw_faces = det.detect(bgr)
    if raw_faces is None or len(raw_faces) == 0:
        return fid, []

    results: list[tuple[int, float, float, float, float, float, bytes]] = []
    for face in raw_faces:
        fx, fy, fw, fh = float(face[0]), float(face[1]), float(face[2]), float(face[3])
        score = float(face[14]) if len(face) > 14 else 0.0
        if fw < MIN_FACE_PX or fh < MIN_FACE_PX or score < DEFAULT_DET_SCORE:
            continue
        try:
            aligned = rec.alignCrop(bgr, face)
            feat = np.asarray(rec.feature(aligned), dtype=np.float32).reshape(-1)
            norm = float(np.linalg.norm(feat))
            if norm < 1e-12:
                continue
            feat = feat / norm
        except Exception:
            continue

        bx = max(0.0, min(1.0, fx / w))
        by = max(0.0, min(1.0, fy / h))
        bw = max(0.0, min(1.0 - bx, fw / w))
        bh = max(0.0, min(1.0 - by, fh / h))
        results.append((fid, bx, by, bw, bh, score, feat.tobytes()))
    return fid, results


def run_face_scan_job(
    db: DatabaseManager,
    batch_size: int = 48,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
    auto_cluster_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    auto_cluster_min_faces: int = 2,
    include_videos: bool = False,
) -> dict:
    """
    未スキャンのファイルに対して並列顔検出＋特徴抽出を行い、完了後に自動クラスタリングする。
    既定では写真のみ対象（動画をスキップして走査を高速化）。
    一時停止・再開・中止に対応し、途中までスキャンした分だけでもクラスタリング・確認可能。
    """
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    _models.ensure_models(status_cb=emit)

    stats0 = db.get_face_scan_stats(FACE_MODEL_ID, include_videos=include_videos)
    total_pending = stats0["pending"]
    if total_pending == 0:
        emit(f"顔スキャンは完了済みです（検出 {stats0['total_faces']:,} 顔）")
        cluster_res = cluster_faces(
            db,
            similarity_threshold=auto_cluster_threshold,
            min_faces=auto_cluster_min_faces,
        )
        return {
            "scanned": 0,
            "faces_found": 0,
            "total": stats0["total"],
            "stopped": False,
            "people_count": cluster_res["people_count"],
        }

    workers = max(2, min(8, config.ANALYZE_WORKERS))
    processed = 0
    faces_found = 0
    stopped = False
    cursor_id = 0

    emit(f"顔スキャンを開始 (YuNet + SFace / {workers}並列): 対象 {total_pending:,} 件")
    prog(0, total_pending)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            pause_wait()
            if stop():
                stopped = True
                break

            batch = db.get_files_needing_face_scan(
                FACE_MODEL_ID, limit=batch_size, after_id=cursor_id, include_videos=include_videos
            )
            if not batch:
                break
            cursor_id = batch[-1][0]

            futures = [pool.submit(_detect_faces_single, fid, path, ext) for fid, path, ext in batch]
            scan_counts: list[tuple[int, int]] = []
            face_rows: list[tuple[int, float, float, float, float, float, bytes]] = []
            for fut in futures:
                fid, detected = fut.result()
                scan_counts.append((fid, len(detected)))
                face_rows.extend(detected)

            db.save_face_scan_batch(FACE_MODEL_ID, scan_counts, face_rows)
            processed += len(batch)
            faces_found += len(face_rows)

            prog(min(processed, total_pending), total_pending)
            emit(
                f"顔スキャン中: {min(processed, total_pending):,} / {total_pending:,} 件"
                f"（検出 {faces_found:,} 顔）"
            )

    emit("検出した顔を人物ごとにクラスタリング中...")
    cluster_res = cluster_faces(
        db,
        similarity_threshold=auto_cluster_threshold,
        min_faces=auto_cluster_min_faces,
    )

    if stopped:
        emit(
            f"中止しました（今回 {processed:,} 件スキャン・{faces_found:,} 顔検出 / "
            f"{cluster_res['people_count']} 人に分類）"
        )
    else:
        emit(
            f"完了: {processed:,} 件をスキャンし {faces_found:,} 顔を検出、"
            f"{cluster_res['people_count']} 人にグループ化しました"
        )

    return {
        "scanned": processed,
        "faces_found": faces_found,
        "total": stats0["total"],
        "stopped": stopped,
        "people_count": cluster_res["people_count"],
    }
