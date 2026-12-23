"""
重複判定サービス。

簡易ハッシュ (先頭 8KB の MD5) で重複候補になったファイルについて、
ファイル全体の MD5 を計算して full_hash カラムへ保存する。
PyQt 版の FullHashThread と同じ処理を、Qt に依存しない同期関数として提供し、
FastAPI (Tauri UI) からも「完全 (精密)」モードを利用できるようにする。
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
from typing import Callable, Optional

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024  # 1MB
MAX_FILES = 50000


#: 写しに付く名前（「写真 - コピー」「写真 (1)」「写真_1」など）
_COPY_NAME = re.compile(r"(コピー|copy|[(（]\d+[)）]|_\d{1,2}|_restored)$", re.IGNORECASE)


def split_by_content(quick_hash: str, items: list[dict]) -> list[tuple[str, list[dict], bool]]:
    """
    簡易判定で同じだった写真を、中身が本当に同じ組に分ける。

    Returns:
        [(見分けるための名前, 写真, 最後まで比べたか)] — 1 枚だけになった組は返さない
    """
    if any(not item["full_hash"] for item in items):
        return [(quick_hash, items, False)] if len(items) > 1 else []
    same: dict[str, list[dict]] = {}
    for item in items:
        same.setdefault(item["full_hash"], []).append(item)
    return [(full_hash, group, True) for full_hash, group in same.items() if len(group) > 1]


def choose_original(items: list[dict]) -> dict:
    """残す 1 枚を選ぶ: 写しの名前でないもの → 仕分け済みのもの → 古いもの → 場所の短いもの。"""
    def rank(item: dict):
        stem = os.path.splitext(item["filename"])[0].strip()
        return bool(_COPY_NAME.search(stem)), item["status"] != "sorted", item["mtime"] or 0, len(item["path"]), item["id"]
    return min(items, key=rank)


def file_md5(path: str) -> str:
    """ファイル全体の MD5 を計算する"""
    h = hashlib.md5()
    with open(path, 'rb') as fp:
        while True:
            chunk = fp.read(CHUNK_SIZE)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def run_full_hash(
    db,
    status_cb: Optional[Callable[[str], None]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    should_stop: Optional[Callable[[], bool]] = None,
) -> dict:
    """重複候補ファイルの完全ハッシュを計算する（同期実行）"""
    def status(msg: str) -> None:
        if status_cb:
            status_cb(msg)

    def progress(done: int, total: int) -> None:
        if progress_cb:
            progress_cb(done, total)

    files = db.get_files_needing_full_hash(limit=MAX_FILES)
    total = len(files)
    if total == 0:
        status("見比べる写真はありません")
        progress(0, 0)
        return {"total": 0, "hashed": 0, "failed": 0, "stopped": False}

    status(f"{total} 枚の中身を見比べています...")
    hashed = 0
    failed = 0
    stopped = False

    for done, (fid, path, _size) in enumerate(files, 1):
        if should_stop and should_stop():
            stopped = True
            break
        if not os.path.exists(path):
            failed += 1
        else:
            try:
                db.update_full_hash(fid, file_md5(path))
                hashed += 1
            except OSError as exc:
                failed += 1
                logger.warning("Full hash read error: %s: %s", path, exc)
            except Exception as exc:
                failed += 1
                logger.error("Full hash error: %s: %s", path, exc, exc_info=True)
        progress(done, total)
        if done % 20 == 0 or done == total:
            status(f"中身を見比べています: {done}/{total} 枚")

    if not stopped:
        status(f"{hashed} 枚の中身を見比べました" + (f"（{failed} 枚は読めませんでした）" if failed else ""))
    return {"total": total, "hashed": hashed, "failed": failed, "stopped": stopped}
