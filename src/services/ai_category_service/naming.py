"""AI 自動カテゴリー: まとまりに、日付・地名・もとのフォルダから名前を付ける。"""
from __future__ import annotations

import os
import re
from collections import Counter
from datetime import datetime
from typing import Iterable, Optional, Sequence

import numpy as np

from src.database.embeddings import SortingPhoto
from src.services.organize_service import sanitize_folder_name
from src.utils import strip_folder_mark

from .area_names import area_names
from .context import PhotoContext

#: まとまりの写真のうち、この割合がそろっていれば手がかりとして使う
_MOST = 0.7
#: スマホやアプリが自動で作る、中身を表さないフォルダ名
_PLAIN_FOLDER = re.compile(
    r"^([\d_\s.-]*(camera|dcim|wechat|weixin|line|screenshots?|download(s|ed)?|pictures?|photos?|images?|img|album"
    r"|allmedias|写真(アルバム)?|未分類|移行|移動|その他|フォルダー?|スクリーンショット|カテゴリー別|イベント別)"
    r"|\d{3}[a-z_]+|.*から移[行植]|[\d_\s.-]+)$",
    re.IGNORECASE,
)


def _common(values: Iterable[Optional[str]], total: int) -> Optional[str]:
    counts = Counter(value for value in values if value)
    if not counts:
        return None
    value, count = counts.most_common(1)[0]
    return value if count >= total * _MOST else None


def _when(taken: np.ndarray) -> Optional[str]:
    """同じ日・同じ月・同じ年のどれかにそろっていれば、いちばん細かいもの。"""
    known = [datetime.fromtimestamp(t) for t in taken if not np.isnan(t)]
    for form in ("%Y-%m-%d", "%Y-%m", "%Y"):
        same = _common((day.strftime(form) for day in known), len(taken))
        if same:
            return same
    return None


def _period(taken: np.ndarray) -> Optional[str]:
    """日付がそろわないまとまりの、いつ頃の写真か。はずれた古い日付に引っぱられないよう、両端は除く。"""
    known = taken[~np.isnan(taken)]
    if len(known) < len(taken) * _MOST:
        return None
    first, last = (datetime.fromtimestamp(t).year for t in np.quantile(known, [0.1, 0.9]))
    return f"{first}〜{last}年" if first != last else f"{first}年"


def describe_group(
    photos: Sequence[SortingPhoto], context: PhotoContext, members: list[int], root: Optional[str]
) -> tuple[str, str]:
    """
    まとまりの名前の案と、手がかりの説明。手がかりが無ければ、どちらも空。

    名前は「2024-05-03_松本市」のように、日付のあとに、もとのフォルダ名か地名を付ける。
    root: 対象フォルダ。そのすぐ下にある写真は、もとのフォルダが無いものとして扱う
    """
    index = np.array(members)
    when = _when(context.taken[index])
    area = _common(area_names(context.lat[index], context.lon[index]), len(members))
    top = os.path.normcase(os.path.normpath(root)) if root else ""
    parents = (os.path.dirname(photos[i].path) for i in members)
    folders = (os.path.basename(parent) for parent in parents if os.path.normcase(os.path.normpath(parent)) != top)
    folder = _common((name for name in folders if not _PLAIN_FOLDER.match(name)), len(members))
    clues = [text for text in (when or _period(context.taken[index]), area, f"もとのフォルダ「{folder}」" if folder else None) if text]
    where = strip_folder_mark(folder) if folder else area
    name = "_".join(part for part in (when, where) if part) if where or (when and len(when) > 4) else ""
    return sanitize_folder_name(name) if name else "", " ・ ".join(clues)


class NameBook:
    """もう使われている名前を覚えておき、重ならない名前を返す"""

    def __init__(self, photos: Sequence[SortingPhoto]) -> None:
        folders = {part for folder in {os.path.dirname(p.path) for p in photos} for part in folder.split(os.sep)}
        self._used = {strip_folder_mark(part).casefold() for part in folders if strip_folder_mark(part) != part}

    def unique(self, name: str) -> str:
        """同じ名前があれば _2, _3 … を付ける。別のまとまりが 1 つのフォルダに混ざらないようにするため。"""
        candidate, number = name, 1
        while candidate.casefold() in self._used:
            number += 1
            candidate = f"{name}_{number}"
        self._used.add(candidate.casefold())
        return candidate
