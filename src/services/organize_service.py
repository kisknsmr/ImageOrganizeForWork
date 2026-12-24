"""
Qt 非依存のスマート整理（イベントグルーピング）サービス。

既存の EventGrouper（src/event_grouper.py、Qt 非依存）の時間ベースグルーピングを再利用し、
FastAPI から呼び出せるプレビュー / 適用 API を提供する。

CLIP を使った内容ベース・ハイブリッドのグルーピングは AIWorker（QThread）に依存しているため
API サーバーからは利用できない。capabilities() で利用可否を返し、フロントエンド側で
時間ベースのみを有効化する。
"""
from __future__ import annotations

import importlib.util
import logging
import os
import re
from typing import Optional

from src.event_grouper import EventGrouper
from src.database import DatabaseManager
from src.services.callbacks import StatusCallback
from src.services.move_service import move_groups
from src.utils import USER_FOLDER_PREFIX, is_in_ai_folder

logger = logging.getLogger(__name__)

# Windows で使えない文字 + パス区切りをフォルダ名から除去する
_INVALID_FOLDER_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def capabilities() -> dict:
    """整理モードごとの利用可否を返す。"""
    onnx_ok = (
        importlib.util.find_spec("onnxruntime") is not None
        and importlib.util.find_spec("tokenizers") is not None
        and importlib.util.find_spec("huggingface_hub") is not None
    )
    torch_ok = (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
    )
    return {
        "time": True,
        "content": onnx_ok,
        "hybrid": onnx_ok,
        "ai_dependencies_installed": onnx_ok or torch_ok,
    }


def sanitize_folder_name(name: str) -> str:
    """グループ名を安全なフォルダ名に変換する。空になる場合は '無題' を返す。"""
    cleaned = _INVALID_FOLDER_CHARS.sub("_", name).strip().rstrip(".")
    return cleaned or "無題"


def build_time_groups(
    db: DatabaseManager,
    gap_hours: float = 6.0,
    min_group_size: int = 1,
    max_items_per_group: int = 8,
    unit: str = "gap",
) -> list[dict]:
    """
    撮影日時でイベントグループを構築して JSON 化可能な形で返す。

    unit="day" は 1 日ごと、"gap" は gap_hours 以上あいたら別のイベントにする。

    Returns:
        [{ id, suggested_name, start_time, end_time, count, file_ids, items }, ...]
        items はプレビュー用に先頭 max_items_per_group 件のみ詳細を含む。
    """
    # 自分で作ったフォルダ（_MY_）の写真は、人が決めた置き場所なので動かさない
    files = [f for f in db.get_all_files_with_info() if not is_in_ai_folder(f["path"], USER_FOLDER_PREFIX)]
    grouper = EventGrouper(db)
    if unit == "day":
        events = grouper.group_by_day(files)
    else:
        events = grouper.group_by_time(files, gap_hours=gap_hours)

    groups: list[dict] = []
    for event in events:
        if event["count"] < min_group_size:
            continue
        file_ids = [f["id"] for f in event["files"]]
        items = []
        for fid in file_ids[:max_items_per_group]:
            row = db.get_file_by_id(fid)
            if row:
                items.append(row)
        groups.append({
            "id": ",".join(str(fid) for fid in file_ids),
            "suggested_name": event["suggested_name"],
            "start_time": event["start_time"].isoformat() if event.get("start_time") else None,
            "end_time": event["end_time"].isoformat() if event.get("end_time") else None,
            "count": event["count"],
            "file_ids": file_ids,
            "items": items,
        })
    return groups


def apply_groups(
    db: DatabaseManager,
    destination_root: str,
    groups: list[dict],
    status_cb: Optional[StatusCallback] = None,
) -> dict:
    """
    グループごとに destination_root/<グループ名> フォルダを作成してファイルを移動する。

    Args:
        groups: [{ "name": str, "file_ids": [int] }, ...]

    Returns:
        move_groups と同じ形。batch_id で、全部まとめて元に戻せる
    """
    root = os.path.normpath(destination_root)
    plan = []
    for group in groups:
        name = sanitize_folder_name(str(group.get("name", "")))
        file_ids = [int(fid) for fid in group.get("file_ids", [])]
        plan.append({"folder": os.path.join(root, name), "label": name, "file_ids": file_ids})
    return move_groups(db, plan, status_cb=status_cb)
