"""
PhotoSortX Phase 1 — ローカル ONNX CLIP による自動カテゴリー発見・分類サービス。

特徴:
  - PyTorch 不要。onnxruntime-directml / onnxruntime + tokenizers + huggingface_hub のみで動作。
  - Windows AMD/Intel/NVIDIA GPU で DirectML アクセラレーション（利用不可時は自動で CPU フォールバック）。
  - 既存サムネイルを優先利用＋マルチスレッド前処理で 26,490 枚規模でも数分で埋め込み完了。
  - 1度計算した特徴ベクトル（512次元 float32）を SQLite に保存するため、
    カテゴリー追加やしきい値調整は 0.1 秒未満で全件再分類できる。
  - 辞書ベースの自動カテゴリー発掘（ゴルフ・食事など枚数が多いテーマだけ自動でフォルダ候補化）＋
    辞書にない未知の視覚クラスター発掘（未命名グループ提案）＋
    安全なバッチ移動＆ワンクリック Undo（move_history）を提供。

ファイルの分担:
  - concepts.py    … 概念（カテゴリー）の定義と標準リスト
  - clip_engine.py … ONNX CLIP エンジン（モデル読み込み・前処理・特徴ベクトル化）
  - embedding.py   … 全写真の特徴ベクトルを計算するジョブ
  - discovery.py   … カテゴリー候補と未知のまとまりの発見
  - context.py     … 写真ごとの手がかり（撮影日時・場所・出来事）
  - learning.py    … もう分けたフォルダを見本にして、行き先を決める計算
  - grouping.py    … 見た目・出来事・場所の近い写真をまとめる計算
  - places.py      … よく行く場所の一覧と、名前を付けた場所
  - area_names.py  … 位置から地名を引く（外へつながない）
  - naming.py      … まとまりに日付・地名・もとのフォルダから名前を付ける
  - regroup.py     … 未分類の写真だけを、条件を変えてまとめ直す処理
  - moves.py       … カテゴリーフォルダへの移動と元に戻す処理
"""
from __future__ import annotations

from PIL import Image

# 200MP クラスのスマホ超高解像度写真も DecompressionBombError で落とさず読めるよう上限を緩和
if Image.MAX_IMAGE_PIXELS is not None and Image.MAX_IMAGE_PIXELS < 500_000_000:
    Image.MAX_IMAGE_PIXELS = 500_000_000

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from .clip_engine import EMBED_DIM, MODEL_ID, MODEL_REPO, OnnxClipEngine, get_clip_engine, runtime_capabilities
from .concepts import DEFAULT_CONCEPT_CATALOG, ConceptSpec
from .discovery import discover_categories
from .embedding import run_embedding_job
from .moves import apply_category_plan, existing_folder, undo_move_batch
from .places import list_places
from .regroup import regroup_photos

__all__ = [
    "ConceptSpec",
    "DEFAULT_CONCEPT_CATALOG",
    "EMBED_DIM",
    "MODEL_ID",
    "MODEL_REPO",
    "OnnxClipEngine",
    "apply_category_plan",
    "discover_categories",
    "existing_folder",
    "get_clip_engine",
    "list_places",
    "regroup_photos",
    "run_embedding_job",
    "runtime_capabilities",
    "undo_move_batch",
]
