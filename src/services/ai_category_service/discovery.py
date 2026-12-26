"""
AI 自動カテゴリー: まだ分けていない写真の、フォルダ候補を作る。

写真 1 枚は 1 つの候補にだけ入れる。確かな手がかりから順に決める。
  1. 名前を付けた場所で撮った写真
  2. 自分で足したカテゴリーに合う写真
  3. もう分けたフォルダの写真に似た写真
  4. 標準のテーマ（食事・旅行など）に合う写真
  5. 残りのうち、見た目・出来事・場所の近い写真のまとまり
"""
from __future__ import annotations

import logging
import os
import re
import threading
from collections import Counter
from typing import Optional, Sequence

import numpy as np

from src.config import config
from src.database import DatabaseManager
from src.database.embeddings import SortingPhoto
from src.utils import AI_FOLDER_PREFIX, USER_FOLDER_PREFIX, strip_folder_mark

from .clip_engine import (
    MODEL_ID,
    OnnxClipEngine,
    _engine,
)
from .concepts import DEFAULT_CONCEPT_CATALOG, ConceptSpec
from .context import PhotoContext, build_context
from .grouping import group_photos
from .learning import suggest_folders
from .moves import default_destination, last_folder_number
from .naming import NameBook, describe_group
from .places import at_place

logger = logging.getLogger(__name__)

#: 見本がこれより少ないフォルダは、似ているかどうかを当てにできない
MIN_FOLDER_SAMPLES = 20
#: まとまりの写真のうち、この割合が同じテーマに近ければ、手がかりとして見せる
_THEME_SHARE = 0.6

_SCREENSHOT_RE = re.compile(
    r"(screenshot|screen[\s_-]?shot|スクリーンショット|スクショ|snip|capture_\d+)",
    re.IGNORECASE,
)


def _build_concept_specs(db: DatabaseManager) -> list[ConceptSpec]:
    """標準テーマ辞書 + ユーザー追加カスタムカテゴリを統合して返す。"""
    specs: list[ConceptSpec] = list(DEFAULT_CONCEPT_CATALOG)
    existing_names = {s.name for s in specs}

    prefix = config.AI_FOLDER_PREFIX
    for custom in db.get_custom_categories_with_prompts():
        raw_name = custom["name"].strip()
        if not raw_name:
            continue
        custom_prompt = custom.get("prompt")
        # 過去バグで移動先フォルダ名（_AI_...）がプロンプト無しで自動記録された残骸は除外する
        if prefix and raw_name.startswith(prefix) and not custom_prompt:
            continue
        name = raw_name[len(prefix):].strip() if (prefix and raw_name.startswith(prefix)) else raw_name
        if not name:
            continue
        prompts = (
            (custom_prompt, f"a photo of {custom_prompt}")
            if custom_prompt
            else (f"a photo of {name}", name)
        )
        if name in existing_names:
            # 既存辞書名にユーザーがカスタムプロンプトを上書きした場合
            if custom_prompt:
                specs = [
                    ConceptSpec(name, prompts, source="custom") if s.name == name else s
                    for s in specs
                ]
        else:
            specs.append(ConceptSpec(name, prompts, source="custom"))
            existing_names.add(name)
    return specs


def _marked_folder(path: str) -> Optional[str]:
    """写真が入っている、印（_AI_ / _MY_）の付いたいちばん上のフォルダ。無ければ None。"""
    parts = os.path.dirname(os.path.normpath(path)).split(os.sep)
    for depth, part in enumerate(parts, start=1):
        if part.startswith((AI_FOLDER_PREFIX, USER_FOLDER_PREFIX)):
            return os.sep.join(parts[:depth])
    return None


def _group_similarity(photos_per_group: int) -> float:
    """
    まとまりの中心から、どこまで離れた写真を入れるか。細かく分けるときほど、よく似た写真だけにする。

    まだ分けていない写真 2,752 枚で、ざっくり・ふつう・細かくが 26・60・114 組に分かれた値。
    """
    if photos_per_group >= 45:
        return 0.68
    return 0.72 if photos_per_group >= 20 else 0.78


def _theme_clue(best: np.ndarray, specs: list[ConceptSpec]) -> str:
    """まとまりの写真の多くが、どのテーマに近いか。"""
    number, count = Counter(int(i) for i in best).most_common(1)[0]
    return f"「{specs[number].name}」に近い" if count >= len(best) * _THEME_SHARE else ""


class _LearnedCache:
    """直前に見本から決めた行き先。条件のつまみを動かすたびに、同じ計算をやり直さないため"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: Optional[int] = None
        self._value: tuple[np.ndarray, np.ndarray] = (np.empty(0), np.empty(0))

    def get(self, vectors, context: PhotoContext, label, kinds: int, targets) -> tuple[np.ndarray, np.ndarray]:
        key = hash((vectors.tobytes(), label.tobytes(), targets.tobytes(), context.event.tobytes(),
                    context.lat.tobytes(), context.lon.tobytes()))
        with self._lock:
            if key != self._key:
                self._value = suggest_folders(vectors, context, label, kinds, targets)
                self._key = key
            return self._value


_learned = _LearnedCache()


def _theme_scores(clip: OnnxClipEngine, specs: list[ConceptSpec], vectors: np.ndarray,
                  photos: Sequence[SortingPhoto]) -> np.ndarray:
    """写真 × テーマの近さ。"""
    prompts = clip.encode_texts([prompt for spec in specs for prompt in spec.prompts])
    themes, start = [], 0
    for spec in specs:
        mean = prompts[start:start + len(spec.prompts)].mean(axis=0)
        themes.append(mean / max(float(np.linalg.norm(mean)), 1e-12))
        start += len(spec.prompts)
    scores = vectors @ np.stack(themes, axis=0).T
    # スクリーンショットは、ファイル名でも見分けられる
    screenshot = next((i for i, spec in enumerate(specs) if spec.name == "スクリーンショット"), None)
    if screenshot is not None:
        for row, photo in enumerate(photos):
            if _SCREENSHOT_RE.search(photo.filename):
                scores[row, screenshot] += 0.08
    return scores


def discover_categories(
    db: DatabaseManager,
    min_score: float = 0.22,
    min_category_count: int = 5,
    include_unknown_clusters: bool = True,
    only_unsorted: bool = False,
    max_preview_items: int = 12,
    engine: Optional[OnnxClipEngine] = None,
    include_videos: bool = False,
    photos_per_group: int = 30,
    learn_folders: bool = True,
    use_context: bool = True,
    min_confidence: float = 0.8,
) -> dict:
    """
    保存済みの AI の特徴から、フォルダ候補を作って返す（写真も記録も変えない）。

    photos_per_group: 新しいまとまり 1 組の枚数のめやす。小さいほど細かく分かれる
    learn_folders: もう分けたフォルダを見本にする
    use_context: 撮影日時と場所も使って、まとまりを作る
    min_confidence: 見本のフォルダに入れてよいとする、正しさの見込み
    """
    everything = db.load_sorting_photos(MODEL_ID, include_videos=include_videos)
    specs = _build_concept_specs(db)
    context = build_context(everything)
    targets = np.array(
        [i for i, p in enumerate(everything) if p.is_target and not (only_unsorted and p.status == "sorted")],
        dtype=np.int64)
    photos = [everything[i] for i in targets]
    here = context.take(targets)
    left = np.ones(len(photos), dtype=bool)
    scores = np.zeros(len(photos))
    categories: list[dict] = []

    def add(rows: Sequence[int], values: Sequence[float], **about) -> None:
        """rows の写真を 1 つの候補にする。もうほかの候補には入れない。"""
        left[list(rows)] = False
        categories.append({
            "clues": "", "folder": None, **about,
            "count": len(rows),
            "avg_score": round(float(np.mean(values)), 3),
            "min_score": round(float(min(values)), 3),
            "max_score": round(float(max(values)), 3),
            "file_ids": [photos[i].id for i in rows],
            "items": [_preview(photos[i], value) for i, value in zip(rows, values)][:max_preview_items],
        })

    if photos:
        vectors = np.vstack([np.frombuffer(p.vector, dtype=np.float32) for p in everything])
        folder_of = [None if p.is_target else _marked_folder(p.path) for p in everything]
        folders = {folder.casefold(): folder for folder in folder_of if folder}

        # 1. 名前を付けた場所
        by_name = {strip_folder_mark(os.path.basename(folder)): folder for folder in folders.values()}
        spots: dict[str, np.ndarray] = {}
        for place in db.list_named_places():
            inside = at_place(here, (place["lat"], place["lon"]))
            spots[place["name"]] = spots.get(place["name"], False) | inside
        for name, inside in spots.items():
            rows = np.flatnonzero(inside & left)
            if rows.size:
                guessed = int(here.borrowed[rows].sum())
                add(rows, [1.0] * len(rows), id=f"place:{name}", name=name, source="place", folder=by_name.get(name),
                    clues=f"うち {guessed:,} 枚は、前後に撮った写真の場所から推定" if guessed else "")

        # 2. 自分で足したカテゴリー、4. 標準のテーマ
        near = _theme_scores(engine or _engine, specs, vectors[targets], photos)
        best = near.argmax(axis=1)
        scores = near[np.arange(len(photos)), best]
        custom = np.array([spec.source == "custom" for spec in specs])

        def add_themes(wanted: np.ndarray) -> None:
            found = []
            for number, spec in enumerate(specs):
                rows = np.flatnonzero(left & wanted & (best == number) & (scores >= min_score))
                # 自分で足したカテゴリーは、1 枚だけでも出す
                if rows.size and rows.size >= (1 if spec.source == "custom" else min_category_count):
                    found.append((rows[np.argsort(-scores[rows], kind="stable")], spec))
            for rows, spec in sorted(found, key=lambda item: -len(item[0])):
                add(rows, [float(scores[i]) for i in rows], id=f"concept:{spec.name}", name=spec.name,
                    source=spec.source)

        add_themes(custom[best])

        # 3. もう分けたフォルダに似た写真
        if learn_folders:
            sizes = Counter(folder.casefold() for folder in folder_of if folder)
            usable = sorted(key for key, size in sizes.items() if size >= MIN_FOLDER_SAMPLES)
            if len(usable) >= 2:
                number_of = {key: number for number, key in enumerate(usable)}
                label = np.array([number_of.get(folder.casefold(), -1) if folder else -1 for folder in folder_of])
                guess, chance = _learned.get(vectors, context, label, len(usable), targets)
                found = []
                for number, key in enumerate(usable):
                    rows = np.flatnonzero(left & (guess == number) & (chance >= min_confidence))
                    if rows.size:
                        found.append((rows[np.argsort(-chance[rows], kind="stable")], folders[key], sizes[key]))
                for rows, folder, size in sorted(found, key=lambda item: -len(item[0])):
                    add(rows, [float(chance[i]) for i in rows], id=f"folder:{folder}", source="folder", folder=folder,
                        name=strip_folder_mark(os.path.basename(folder)), clues=f"見本 {size:,} 枚")

        add_themes(~custom[best])

        # 5. 残りの写真のまとまり
        if include_unknown_clusters:
            rest = np.flatnonzero(left)
            groups = group_photos(
                vectors[targets[rest]], here.take(rest) if use_context else None,
                photos_per_group=photos_per_group, min_similarity=_group_similarity(photos_per_group),
                min_count=max(2, min_category_count))
            book = NameBook(everything)
            number = last_folder_number(db, "未命名グループ") if groups else 0
            for group in groups:
                rows = [int(rest[i]) for i, _score in group]
                name, clues = describe_group(photos, here, rows, db.get_setting("root_path"))
                if not name:
                    number += 1
                    clues = " ・ ".join(text for text in (_theme_clue(best[rows], specs), clues) if text)
                # 中心にいちばん近い写真の番号を使う。順番の番号だと、移したあとに別の組が
                # 同じ番号になり、画面で付けた名前まで受け継いでしまう
                add(rows, [score for _i, score in group], id=f"cluster:{photos[rows[0]].id}", source="cluster",
                    name=book.unique(name) if name else f"未命名グループ_{number:02d}", clues=clues)

    rest = np.flatnonzero(left)
    return {
        "embedding_stats": db.get_embedding_stats(MODEL_ID, include_videos=include_videos),
        "analyzed_count": len(photos),
        "categories": categories,
        "unclassified_count": len(rest),
        "unclassified_ids": [photos[i].id for i in rest],
        "unclassified_items": [_preview(photos[i], float(scores[i])) for i in rest[:max_preview_items]],
        "available_concepts": [{"name": s.name, "source": s.source} for s in specs],
        "destination_default": default_destination(db),
        "ai_folder_prefix": config.AI_FOLDER_PREFIX,
    }


def _preview(photo: SortingPhoto, score: float) -> dict:
    return {"id": photo.id, "filename": photo.filename, "path": photo.path, "score": round(score, 3)}
