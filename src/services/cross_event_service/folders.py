"""クロス分類: 深掘りの対象にできるフォルダ（AI 分類済み + AI 未分類フォルダ）の一覧。"""
from __future__ import annotations

import logging
import os
from typing import Optional

from src.config import config
from src.database import DatabaseManager
from src.utils import (
    AI_PEOPLE_PREFIX,
    USER_FOLDER_PREFIX,
    is_ai_sorted_dirname,
    is_in_ai_folder,
    strip_folder_mark,
)

logger = logging.getLogger(__name__)


def list_cross_folders(
    db: DatabaseManager,
    include_videos: bool = False,
    regular_limit: Optional[int] = 16,
) -> list[dict]:
    """
    深掘り対象となるフォルダ一覧を返す。
    - AI 分類済みフォルダ（どの階層にある _AI_* および カテゴリー別 配下、_AI_人物_* は除外）
    - 自分で作った印つきのフォルダ（_MY_*。is_my_folder が True）
    - AI 未分類の通常フォルダ（直下に画像が入っているフォルダ、上位 regular_limit 件。None なら全部）
    """
    root = db.get_setting("root_path")
    if not root or not os.path.isdir(root):
        return []

    norm_root = os.path.normpath(root)
    allowed = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
    trash_folder = db.get_trash_folder()
    trash_key = os.path.normcase(os.path.normpath(trash_folder)) if trash_folder else ""

    ai_items: list[dict] = []
    my_items: list[dict] = []
    regular_items: list[dict] = []
    seen_norm: set[str] = set()

    def _inspect_dir(folder: str, is_ai: bool, is_mine: bool = False) -> None:
        np = os.path.normpath(folder)
        key = os.path.normcase(np)
        if key in seen_norm or not os.path.isdir(np):
            return
        if trash_key and (key == trash_key or key.startswith(trash_key + os.sep)):
            return
        seen_norm.add(key)

        file_count = 0
        sub_event_count = 0
        try:
            for entry in os.scandir(np):
                if entry.is_dir():
                    sub_event_count += 1
                elif entry.is_file():
                    if os.path.splitext(entry.name)[1].lower() in allowed:
                        file_count += 1
        except OSError:
            return

        if not is_ai and not is_mine and file_count == 0:
            return

        raw_name = os.path.basename(np)
        if is_ai or is_mine:
            label = strip_folder_mark(raw_name)
            display_name = raw_name
        else:
            try:
                rel = os.path.relpath(np, norm_root)
                display_name = "ライブラリ直下" if rel in (".", "") else rel
            except ValueError:
                display_name = raw_name
            label = raw_name

        entry_dict = {
            "name": display_name,
            "theme_label": label or raw_name,
            "path": np,
            "file_count": file_count,
            "sub_event_count": sub_event_count,
            "is_ai_folder": is_ai,
            "is_my_folder": is_mine,
        }
        if is_mine:
            my_items.append(entry_dict)
        elif is_ai:
            ai_items.append(entry_dict)
        else:
            regular_items.append(entry_dict)

    # ライブラリ配下を走査し、どの階層にある _AI_* も未分類通常フォルダも漏れなく拾う
    for dirpath, dirnames, _filenames in os.walk(norm_root):
        dp_key = os.path.normcase(os.path.normpath(dirpath))
        if trash_key and (dp_key == trash_key or dp_key.startswith(trash_key + os.sep)):
            dirnames[:] = []
            continue

        base = os.path.basename(dirpath)
        parent_base = os.path.basename(os.path.dirname(dirpath))
        if base.startswith(AI_PEOPLE_PREFIX):
            dirnames[:] = []
            continue

        if base.startswith(USER_FOLDER_PREFIX):
            _inspect_dir(dirpath, is_ai=False, is_mine=True)
            dirnames[:] = []
            continue

        is_ai_root_folder = (
            is_ai_sorted_dirname(base, config.AI_FOLDER_PREFIX)
            or (parent_base == "カテゴリー別" and dirpath != norm_root)
        )
        if is_ai_root_folder:
            _inspect_dir(dirpath, is_ai=True)
            # _AI_* の下のイベントサブフォルダは深掘り済みなので候補一覧へは展開しない
            dirnames[:] = []
            continue

        # 通常フォルダ（未分類）を候補として収集
        _inspect_dir(dirpath, is_ai=False)

        # 隠しフォルダ・ゴミ箱・人物フォルダを除外して降下
        dirnames[:] = [
            d for d in sorted(dirnames)
            if not d.startswith(".") and not d.startswith(AI_PEOPLE_PREFIX)
        ]

    ai_items.sort(key=lambda x: (-x["file_count"], x["name"]))
    my_items.sort(key=lambda x: (-x["file_count"], x["name"]))
    regular_items.sort(key=lambda x: (-x["file_count"], x["name"]))
    return ai_items + my_items + regular_items[:regular_limit]


def _source_label_for_path(path: str, root_path: Optional[str]) -> str:
    """引き寄せ元フォルダを人間向けの短いラベルへ変換する（AI 分類済み / 未分類を明示）。"""
    parent = os.path.basename(os.path.dirname(path))
    if is_in_ai_folder(path, config.AI_FOLDER_PREFIX):
        if parent.startswith(config.AI_FOLDER_PREFIX):
            clean = parent[len(config.AI_FOLDER_PREFIX) :] or parent
            return f"AI:{clean}"
        if root_path:
            try:
                rel = os.path.relpath(os.path.dirname(path), root_path)
                for part in rel.split(os.sep):
                    if part.startswith(config.AI_FOLDER_PREFIX):
                        return f"AI:{part[len(config.AI_FOLDER_PREFIX) :]}"
            except ValueError:
                pass
        return f"AI:{parent}"

    if root_path:
        try:
            rel = os.path.relpath(os.path.dirname(path), root_path)
            if rel in (".", ""):
                return "未分類(直下)"
            parts = [p for p in rel.split(os.sep) if p]
            return f"未分類({parts[-1]})" if parts else "未分類"
        except ValueError:
            pass
    return f"未分類({parent})" if parent else "未分類"
