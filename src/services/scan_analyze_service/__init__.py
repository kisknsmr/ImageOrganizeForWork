"""
Qt 非依存のスキャン・解析サービス。
Tauri/FastAPI から利用することを想定した同期処理APIを提供する。

- scan.py    … フォルダを走査して DB に登録する（run_scan / count_disk_files）
- analyze.py … 未解析の画像を解析する（run_analyze と解析の道具）
"""
from .analyze import run_analyze
from .scan import count_disk_files, run_scan

__all__ = ["count_disk_files", "run_analyze", "run_scan"]
