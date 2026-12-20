"""
PhotoSortX Phase 2 — ローカル顔認識・人物クラスタリング＆人物別フォルダ出力サービス。

構成（100% ローカル・完全無料・商用利用可能ライセンス）:
  - 顔検出: OpenCV Zoo YuNet (face_detection_yunet_2023mar.onnx, MIT)
  - 顔特徴: OpenCV Zoo SFace (face_recognition_sface_2021dec.onnx, Apache-2.0)
  - クラスタリング: 128次元コサイン類似度による重心検証付きクラスタリング（名前付け済み人物を保持）
  - 出力: 既定は NTFS ハードリンク（追加容量 0 バイト）で `<出力先>/_AI_人物_<名前>/` へ配置
          （別ドライブ等でハードリンク不可の場合はコピーへ自動フォールバック可）。
          `_AI_` で始まるため次回の走査・前処理・AIシーン解析から自動除外される。

ファイルの分担:
  - models.py     … モデルの定数とモデルファイルの用意
  - scan.py       … 顔の検出と特徴ベクトルの保存（スキャンジョブ）
  - clustering.py … 人物ごとのまとめ（クラスタリング）
  - avatar.py     … 顔アイコン画像の切り出し
  - export.py     … 人物別フォルダへの出力と元に戻す処理
"""
from __future__ import annotations

from PIL import Image

# 200MP クラスのスマホ超高解像度写真も読めるよう上限を緩和
if Image.MAX_IMAGE_PIXELS is not None and Image.MAX_IMAGE_PIXELS < 500_000_000:
    Image.MAX_IMAGE_PIXELS = 500_000_000

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from src.utils import AI_PEOPLE_PREFIX

from .avatar import crop_face_avatar_bytes
from .clustering import cluster_faces
from .export import ExportMode, default_people_destination, export_people_folders, undo_people_export_batch
from .models import (
    DEFAULT_DET_SCORE,
    DEFAULT_SIMILARITY_THRESHOLD,
    DETECT_MAX_SIDE,
    FACE_MODEL_ID,
    MIN_FACE_PX,
    SFACE_FILE,
    SFACE_REPO,
    YUNET_FILE,
    YUNET_REPO,
    FaceModelPaths,
    runtime_capabilities,
)
from .scan import run_face_scan_job

__all__ = [
    "AI_PEOPLE_PREFIX",
    "DEFAULT_DET_SCORE",
    "DEFAULT_SIMILARITY_THRESHOLD",
    "DETECT_MAX_SIDE",
    "ExportMode",
    "FACE_MODEL_ID",
    "FaceModelPaths",
    "MIN_FACE_PX",
    "SFACE_FILE",
    "SFACE_REPO",
    "YUNET_FILE",
    "YUNET_REPO",
    "cluster_faces",
    "crop_face_avatar_bytes",
    "default_people_destination",
    "export_people_folders",
    "run_face_scan_job",
    "runtime_capabilities",
    "undo_people_export_batch",
]
