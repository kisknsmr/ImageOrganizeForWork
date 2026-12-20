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

ファイルの分担:
  - exif.py    … EXIF（撮影日時・GPS）の読み取りとキャッシュ作成ジョブ
  - geocode.py … 地名の取得（Nominatim）と距離の計算
  - folders.py … 深掘りの対象にできる分類フォルダの一覧
  - builder.py … イベントと引き寄せ候補の組み立て
  - apply.py   … イベントごとのフォルダへのまとめ
"""
from __future__ import annotations

from PIL import Image

# 200MP 超高解像度スマホ写真も EXIF 読み取りで落とさないよう上限緩和
if Image.MAX_IMAGE_PIXELS is not None and Image.MAX_IMAGE_PIXELS < 500_000_000:
    Image.MAX_IMAGE_PIXELS = 500_000_000

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:
    pass

from .apply import CompanionMode, apply_cross_events
from .builder import build_cross_events
from .exif import extract_exif_datetime_and_gps, run_exif_scan_job
from .folders import list_cross_folders
from .geocode import haversine_km, reverse_geocode_point, run_geocode_events_job

__all__ = [
    "CompanionMode",
    "apply_cross_events",
    "build_cross_events",
    "extract_exif_datetime_and_gps",
    "haversine_km",
    "list_cross_folders",
    "reverse_geocode_point",
    "run_exif_scan_job",
    "run_geocode_events_job",
]
