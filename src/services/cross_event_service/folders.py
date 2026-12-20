"""クロス分類: 深掘りの対象にできる分類フォルダの一覧。"""
from __future__ import annotations

import logging
import os
from typing import Optional

from src.config import config
from src.database import DatabaseManager
from src.utils import AI_PEOPLE_PREFIX, is_ai_sorted_dirname

logger = logging.getLogger(__name__)


def list_cross_folders(db: DatabaseManager, include_videos: bool = False) -> list[dict]:
    """深掘り対象となる分類済みフォルダ（カテゴリー別 配下および _AI_* フォルダ）の一覧を返す。"""
    root = db.get_setting("root_path")
    if not root or not os.path.isdir(root):
        return []

    allowed = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
    candidates: list[str] = []
    seen_norm: set[str] = set()

    def _add_dir(p: str) -> None:
        np = os.path.normpath(p)
        key = os.path.normcase(np)
        if key not in seen_norm and os.path.isdir(np):
            seen_norm.add(key)
            candidates.append(np)

    cat_root = os.path.join(os.path.normpath(root), "カテゴリー別")
    if os.path.isdir(cat_root):
        try:
            for name in sorted(os.listdir(cat_root)):
                full = os.path.join(cat_root, name)
                if os.path.isdir(full) and not name.startswith(AI_PEOPLE_PREFIX):
                    _add_dir(full)
        except OSError:
            pass

    try:
        for name in sorted(os.listdir(root)):
            full = os.path.join(root, name)
            if (
                os.path.isdir(full)
                and is_ai_sorted_dirname(name, config.AI_FOLDER_PREFIX)
                and not name.startswith(AI_PEOPLE_PREFIX)
            ):
                _add_dir(full)
    except OSError:
        pass

    result: list[dict] = []
    for folder in candidates:
        file_count = 0
        sub_event_count = 0
        try:
            for entry in os.scandir(folder):
                if entry.is_dir():
                    sub_event_count += 1
                elif entry.is_file():
                    if os.path.splitext(entry.name)[1].lower() in allowed:
                        file_count += 1
        except OSError:
            continue
        raw_name = os.path.basename(folder)
        label = (
            raw_name[len(config.AI_FOLDER_PREFIX) :]
            if raw_name.startswith(config.AI_FOLDER_PREFIX)
            else raw_name
        )
        result.append(
            {
                "name": raw_name,
                "theme_label": label or raw_name,
                "path": folder,
                "file_count": file_count,
                "sub_event_count": sub_event_count,
            }
        )

    result.sort(key=lambda x: (-x["file_count"], x["name"]))
    return result


def _source_label_for_path(path: str, root_path: Optional[str]) -> str:
    """引き寄せ元フォルダを人間向けの短いラベルへ変換する（例: 食事・料理 / 未整理）。"""
    parent = os.path.basename(os.path.dirname(path))
    if parent.startswith(config.AI_FOLDER_PREFIX):
        return parent[len(config.AI_FOLDER_PREFIX) :] or parent
    if root_path:
        try:
            rel = os.path.relpath(os.path.dirname(path), root_path)
            if rel in (".", ""):
                return "ライブラリ直下"
            parts = [p for p in rel.split(os.sep) if p]
            for part in parts:
                if part.startswith(config.AI_FOLDER_PREFIX):
                    return part[len(config.AI_FOLDER_PREFIX) :]
            return parts[-1] if parts else "未整理"
        except ValueError:
            pass
    return parent or "未整理"
