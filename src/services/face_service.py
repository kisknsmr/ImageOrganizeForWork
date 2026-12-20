"""
PhotoSortX Phase 2 — ローカル顔認識・人物クラスタリング＆人物別フォルダ出力サービス。

構成（100% ローカル・完全無料・商用利用可能ライセンス）:
  - 顔検出: OpenCV Zoo YuNet (face_detection_yunet_2023mar.onnx, MIT)
  - 顔特徴: OpenCV Zoo SFace (face_recognition_sface_2021dec.onnx, Apache-2.0)
  - クラスタリング: 128次元コサイン類似度による重心検証付きクラスタリング（名前付け済み人物を保持）
  - 出力: 既定は NTFS ハードリンク（追加容量 0 バイト）で `<出力先>/_AI_人物_<名前>/` へ配置
          （別ドライブ等でハードリンク不可の場合はコピーへ自動フォールバック可）。
          `_AI_` で始まるため次回の走査・前処理・AIシーン解析から自動除外される。
"""
from __future__ import annotations

import io
import logging
import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Literal, Optional

import cv2
import numpy as np
from PIL import Image, ImageOps

# 200MP クラスのスマホ超高解像度写真も読めるよう上限を緩和
if Image.MAX_IMAGE_PIXELS is not None and Image.MAX_IMAGE_PIXELS < 500_000_000:
    Image.MAX_IMAGE_PIXELS = 500_000_000

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from src.config import config
from src.database import DatabaseManager
from src.services.organize_service import sanitize_folder_name
from src.utils import AI_PEOPLE_PREFIX, ensure_ai_folder_name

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

StatusCallback = Callable[[str], None]
ProgressCallback = Callable[[int, int], None]
StopPredicate = Callable[[], bool]
PauseHook = Callable[[], None]

ExportMode = Literal["hardlink", "copy", "move"]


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


def cluster_faces(
    db: DatabaseManager,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    min_faces: int = 2,
) -> dict:
    """
    保存済みの全顔ベクトル（128次元）を人物ごとにクラスタリングする。
    ユーザーが名前付け・非表示指定した人物（is_named=1 / ignored=1）は保護し、
    新しい顔が十分似ていればその既存人物へ自動紐付けする。
    """
    rows = db.load_all_faces(FACE_MODEL_ID)
    if not rows:
        return {"total_faces": 0, "people_count": 0, "clustered_faces": 0, "unassigned_faces": 0}

    named_people = db.get_named_people()
    protected_ids = {p["id"] for p in named_people}

    face_ids: list[int] = []
    det_scores: list[float] = []
    bbox_areas: list[float] = []
    current_pids: list[Optional[int]] = []
    vecs: list[np.ndarray] = []

    for r in rows:
        face_ids.append(int(r[0]))
        det_scores.append(float(r[8]))
        bbox_areas.append(float(r[6]) * float(r[7]))
        current_pids.append(r[10])
        v = np.frombuffer(r[9], dtype=np.float32)
        norm = float(np.linalg.norm(v))
        vecs.append(v / max(norm, 1e-12))

    matrix = np.vstack(vecs)  # (M, 128)

    # 1. 既存の保護人物（名前付け済み・非表示）の重心を計算
    protected_centroids: list[tuple[int, np.ndarray]] = []
    for pid in sorted(protected_ids):
        idxs = [i for i, cp in enumerate(current_pids) if cp == pid]
        if not idxs:
            continue
        c = matrix[idxs].mean(axis=0)
        c = c / max(float(np.linalg.norm(c)), 1e-12)
        protected_centroids.append((pid, c))

    existing_assignments: list[tuple[int, int]] = []
    pool_indices: list[int] = []

    if protected_centroids:
        prot_pids = [p[0] for p in protected_centroids]
        prot_mat = np.stack([p[1] for p in protected_centroids], axis=0)
    else:
        prot_pids = []
        prot_mat = None

    for i in range(len(face_ids)):
        cp = current_pids[i]
        if cp in protected_ids:
            # 既に保護人物に割り当てられている顔は維持
            continue
        if prot_mat is not None:
            sims = prot_mat @ matrix[i]
            best_j = int(np.argmax(sims))
            if float(sims[best_j]) >= similarity_threshold:
                existing_assignments.append((prot_pids[best_j], face_ids[i]))
                continue
        pool_indices.append(i)

    # 2. 未割り当ての顔を重心検証付きコサインクラスタリング（品質の高い顔から種を作る）
    pool_indices.sort(key=lambda idx: (det_scores[idx], bbox_areas[idx]), reverse=True)

    cluster_members: list[list[int]] = []
    cluster_sums: list[np.ndarray] = []
    cluster_centroids: list[np.ndarray] = []

    for idx in pool_indices:
        v = matrix[idx]
        if not cluster_centroids:
            cluster_members.append([idx])
            cluster_sums.append(v.copy())
            cluster_centroids.append(v.copy())
            continue

        c_mat = np.stack(cluster_centroids, axis=0)
        sims = c_mat @ v
        best_c = int(np.argmax(sims))
        if float(sims[best_c]) >= similarity_threshold:
            cluster_members[best_c].append(idx)
            cluster_sums[best_c] = cluster_sums[best_c] + v
            c_norm = cluster_sums[best_c] / max(float(np.linalg.norm(cluster_sums[best_c])), 1e-12)
            cluster_centroids[best_c] = c_norm
        else:
            cluster_members.append([idx])
            cluster_sums.append(v.copy())
            cluster_centroids.append(v.copy())

    # 第2パス: 確定した重心へ各顔を再割り当てし、投入順依存のブレを抑える
    if len(cluster_centroids) > 1 and pool_indices:
        c_mat = np.stack(cluster_centroids, axis=0)
        refined: list[list[int]] = [[] for _ in range(len(cluster_centroids))]
        for idx in pool_indices:
            sims = c_mat @ matrix[idx]
            best_c = int(np.argmax(sims))
            if float(sims[best_c]) >= similarity_threshold:
                refined[best_c].append(idx)
        cluster_members = [m for m in refined if m]

    # min_faces 以上あるクラスタだけを「人物_01」… として登録（通行人ノイズを抑制）
    valid_clusters = [m for m in cluster_members if len(m) >= max(1, min_faces)]
    valid_clusters.sort(key=len, reverse=True)

    new_clusters_payload: list[tuple[str, int, list[int]]] = []
    clustered_count = len(existing_assignments) + sum(1 for cp in current_pids if cp in protected_ids)

    for rank, members in enumerate(valid_clusters, start=1):
        # 代表顔: 検出スコアと顔サイズが大きい正面顔を優先
        rep_idx = max(members, key=lambda idx: (det_scores[idx] * 0.7 + min(0.3, bbox_areas[idx] * 3.0)))
        rep_face_id = face_ids[rep_idx]
        member_face_ids = [face_ids[idx] for idx in members]
        new_clusters_payload.append((f"人物_{rank:02d}", rep_face_id, member_face_ids))
        clustered_count += len(member_face_ids)

    db.replace_unnamed_people_and_assign(new_clusters_payload, existing_assignments)
    people = db.list_people_summary(include_ignored=False)

    return {
        "total_faces": len(face_ids),
        "people_count": len(people),
        "clustered_faces": clustered_count,
        "unassigned_faces": max(0, len(face_ids) - clustered_count),
    }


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


def default_people_destination(db: DatabaseManager) -> str:
    root = db.get_setting("root_path")
    if not root:
        return ""
    return os.path.join(os.path.normpath(root), "カテゴリー別")


def _unique_dest_path(folder: str, filename: str) -> str:
    dest = os.path.join(folder, filename)
    if not os.path.exists(dest):
        return dest
    base, ext = os.path.splitext(filename)
    for n in range(1, 1000):
        cand = os.path.join(folder, f"{base}_{n}{ext}")
        if not os.path.exists(cand):
            return cand
    return os.path.join(folder, f"{base}_{int(time.time())}{ext}")


def export_people_folders(
    db: DatabaseManager,
    destination_root: str,
    people_items: list[dict],
    mode: ExportMode = "hardlink",
    *,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """
    チェックされた人物の写真を `<destination_root>/_AI_人物_<名前>/` へ出力する。

    mode:
      - "hardlink"（推奨・既定）: NTFS ハードリンクを作成（追加容量 0 バイト）。
        別ドライブ等で os.link が失敗した場合は自動的にコピーへフォールバック。
      - "copy": 実ファイルをコピー。
      - "move": 実ファイルを移動（move_history 記録）。
    """
    root = os.path.normpath(destination_root.strip())
    if not root:
        raise ValueError("destination_root is empty")

    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    valid_items = [p for p in people_items if p.get("file_ids")]
    total_people = len(valid_items)
    total_files = sum(len(p.get("file_ids", [])) for p in valid_items)

    batch_id = uuid.uuid4().hex[:12]
    hardlinked = 0
    copied = 0
    moved = 0
    skipped = 0
    failed_ids: list[int] = []
    folders_out: list[dict] = []
    history_rows: list[tuple[int, str, str, str]] = []
    processed = 0
    stopped = False
    last_emit_ts = 0.0

    emit(f"人物フォルダ出力を開始: {total_people} 人（延べ {total_files:,} 件）")
    prog(0, total_files)

    for p_idx, item in enumerate(valid_items, start=1):
        pause_wait()
        if stop():
            stopped = True
            break

        raw_name = str(item.get("name", "")).strip()
        folder_name = ensure_ai_folder_name(sanitize_folder_name(raw_name), AI_PEOPLE_PREFIX)
        file_ids = [int(fid) for fid in item.get("file_ids", [])]
        if not file_ids:
            continue

        dest_dir = os.path.join(root, folder_name)
        emit(f"出力中: {folder_name}（{p_idx}/{total_people} 人 · {processed:,} / {total_files:,} 件）")
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except OSError as exc:
            logger.error("export_people_folders mkdir failed %s: %s", dest_dir, exc)
            failed_ids.extend(file_ids)
            processed += len(file_ids)
            prog(processed, total_files)
            folders_out.append({"name": folder_name, "path": dest_dir, "count": 0, "error": str(exc)})
            continue

        folder_ok = 0
        for idx_in_person, fid in enumerate(file_ids, start=1):
            pause_wait()
            if stop():
                stopped = True
                break

            row = db.get_file_by_id(fid)
            if not row or row.get("status") == "trash":
                failed_ids.append(fid)
                processed += 1
                continue
            src = row["path"]
            if not src or not os.path.exists(src):
                failed_ids.append(fid)
                processed += 1
                continue

            filename = row.get("filename") or os.path.basename(src)

            if mode == "move":
                dest_path = db.move_file_returning_dest(fid, src, dest_dir)
                if dest_path is None:
                    failed_ids.append(fid)
                else:
                    moved += 1
                    folder_ok += 1
                    if os.path.abspath(src) != os.path.abspath(dest_path):
                        history_rows.append((fid, src, dest_path, folder_name))
            else:
                # hardlink / copy: 既に同名で同一ファイル（同じ inode / サイズ）が配置済みならスキップ
                candidate = os.path.join(dest_dir, os.path.basename(src))
                already_linked = False
                if os.path.exists(candidate):
                    try:
                        if os.path.samefile(src, candidate):
                            skipped += 1
                            already_linked = True
                    except OSError:
                        pass
                    if not already_linked:
                        candidate = _unique_dest_path(dest_dir, os.path.basename(src))

                if not already_linked:
                    if mode == "hardlink":
                        try:
                            os.link(src, candidate)
                            hardlinked += 1
                            folder_ok += 1
                            history_rows.append((fid, "__LINK__", candidate, folder_name))
                        except OSError:
                            try:
                                shutil.copy2(src, candidate)
                                copied += 1
                                folder_ok += 1
                                history_rows.append((fid, "__LINK__", candidate, folder_name))
                            except OSError as exc:
                                logger.error("export_people_folders fallback copy failed %s: %s", src, exc)
                                failed_ids.append(fid)
                    else:
                        try:
                            shutil.copy2(src, candidate)
                            copied += 1
                            folder_ok += 1
                            history_rows.append((fid, "__LINK__", candidate, folder_name))
                        except OSError as exc:
                            logger.error("export_people_folders copy failed %s: %s", src, exc)
                            failed_ids.append(fid)

            processed += 1
            prog(processed, total_files)
            now = time.monotonic()
            if idx_in_person == 1 or idx_in_person == len(file_ids) or (now - last_emit_ts) >= 0.08:
                last_emit_ts = now
                emit(
                    f"出力中: {folder_name}（{p_idx}/{total_people}）· {filename}"
                    f"（{processed:,} / {total_files:,} 件）"
                )

        folders_out.append({"name": folder_name, "path": dest_dir, "count": folder_ok})
        if stopped:
            break

    if history_rows:
        db.record_move_history(batch_id, history_rows)

    prog(processed, total_files)
    parts: list[str] = []
    if hardlinked:
        parts.append(f"ハードリンク {hardlinked:,} 件")
    if copied:
        parts.append(f"コピー {copied:,} 件")
    if moved:
        parts.append(f"移動 {moved:,} 件")
    if skipped:
        parts.append(f"既存スキップ {skipped:,} 件")
    detail = " / ".join(parts) if parts else "0 件"
    if stopped:
        emit(f"人物フォルダ出力を中止しました（途中まで: {detail} · Undo可）")
    else:
        emit(f"完了: {len(folders_out)} フォルダへ出力しました（{detail}）")

    return {
        "batch_id": batch_id if history_rows else None,
        "mode": mode,
        "hardlinked": hardlinked,
        "copied": copied,
        "moved": moved,
        "skipped": skipped,
        "failed_ids": failed_ids,
        "folders": folders_out,
        "stopped": stopped,
    }


def undo_people_export_batch(
    db: DatabaseManager,
    batch_id: str,
    *,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
) -> dict:
    """
    人物出力バッチを取り消す。
    - ハードリンク/コピーで作成したファイル（src_path == "__LINK__"）は出力先のみ安全に削除（原本は一切触らない）。
    - move で移動したファイルは元のパスへ復元。
    """
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)

    items = db.get_move_batch_items(batch_id)
    if not items:
        emit("取り消す対象が見つかりませんでした")
        return {"batch_id": batch_id, "restored": 0, "removed_links": 0, "failed_ids": [], "removed_dirs": 0}

    total = len(items)
    restored = 0
    removed_links = 0
    failed: list[int] = []
    touched_dirs: set[str] = set()
    last_emit_ts = 0.0

    emit(f"人物フォルダ出力を取り消しています...（0 / {total:,} 件）")
    prog(0, total)

    for idx, (fid, src_path, dest_path, _cat) in enumerate(items, start=1):
        touched_dirs.add(os.path.dirname(dest_path))
        if src_path == "__LINK__":
            try:
                if os.path.exists(dest_path):
                    os.remove(dest_path)
                removed_links += 1
            except OSError:
                failed.append(fid)
        else:
            if db.restore_moved_file(fid, dest_path, src_path):
                restored += 1
            else:
                failed.append(fid)
        prog(idx, total)
        now = time.monotonic()
        if idx == 1 or idx == total or (now - last_emit_ts) >= 0.08:
            last_emit_ts = now
            emit(f"人物フォルダ出力を取り消しています...（{idx:,} / {total:,} 件）")

    db.delete_move_batch(batch_id)

    removed_dirs = 0
    for d in sorted(touched_dirs, key=len, reverse=True):
        try:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
                removed_dirs += 1
        except OSError:
            pass

    prog(total, total)
    if removed_links > 0:
        emit(f"完了: 作成したリンク/コピー {removed_links:,} 件を取り消しました（原本は無傷です）")
    else:
        emit(f"完了: {restored:,} 件を元の場所へ戻しました")

    return {
        "batch_id": batch_id,
        "restored": restored,
        "removed_links": removed_links,
        "failed_ids": failed,
        "removed_dirs": removed_dirs,
    }
