"""
「まとめて移す」: AI が入れ間違えた写真を、日ごとにまとめて別のフォルダへ移すためのサービス。

写真を選ぶ手がかりを 3 つ用意する。
  - 撮影日（同じ日の写真は、仕事なら仕事、私用なら私用のことが多い）
  - もとのフォルダ（分類する前に、どのフォルダにあったか）
  - 見本に似ているか（AI の特徴を使う）
"""
from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Iterable, Optional

import numpy as np

from src.config import config
from src.database import DatabaseManager
from src.services import ai_category_service
from src.services.ai_category_service.moves import default_destination
from src.services.cross_event_service import list_cross_folders
from src.services.move_service import move_groups
from src.services.organize_service import sanitize_folder_name
from src.utils import AI_FOLDER_PREFIX, USER_FOLDER_PREFIX, path_under_root

logger = logging.getLogger(__name__)

#: 見本がこれより少ないと、似ているかどうかを当てにできない
MIN_SAMPLES = 5
#: この点数を超えた写真だけを「似ている」とする。
#: 商品・ガジェット 3,853 枚で、もとが仕事フォルダの写真を見本に測ったとき、当たりが約 8 割になる値
LIKELY_SCORE = 0.2
#: 見本に合わせすぎないための強さ（同じ測定で、並び順がいちばん正しかった値）
_RIDGE = 1e-4
_FOLDS = 5


def _norm_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _library_root(db: DatabaseManager) -> str:
    root = db.get_setting("root_path")
    if not root:
        raise ValueError("対象フォルダが決まっていません。先にホームで選んでください")
    return os.path.normpath(root)


def list_folders(db: DatabaseManager) -> dict:
    """移す元・行き先に選べるフォルダの一覧と、新しいフォルダを作る場所。"""
    return {
        "folders": list_cross_folders(db, regular_limit=None),
        "new_folder_root": default_destination(db),
        "my_folder_prefix": USER_FOLDER_PREFIX,
    }


# ----------------------------------------------------------------------
# 写真の一覧
# ----------------------------------------------------------------------
def _first_homes(db: DatabaseManager) -> dict[int, str]:
    """写真ごとに、最初に動かされる前のフォルダ。一度も動かしていない写真は入らない。"""
    with db.lock:
        rows = db.conn.execute(
            "SELECT file_id, src_path FROM move_history WHERE src_path != '__LINK__' ORDER BY id DESC").fetchall()
    return {int(fid): os.path.dirname(src) for fid, src in rows if fid is not None and src}


def _rows_in_folder(db: DatabaseManager, folder: str) -> list[tuple[int, str, str, float]]:
    """フォルダ直下の写真 (id, パス, ファイル名, 撮影日時)。新しい順。"""
    key = _norm_key(folder)
    with db.lock:
        rows = db.conn.execute(
            """SELECT f.id, f.path, f.filename, COALESCE(NULLIF(x.taken_at, 0), f.mtime, 0) AS taken, f.extension
               FROM files f LEFT JOIN file_exif x ON x.file_id = f.id
               WHERE f.status != 'trash' ORDER BY taken DESC, f.id DESC""").fetchall()
    return [(int(fid), path, name or os.path.basename(path), float(taken))
            for fid, path, name, taken, ext in rows
            if _norm_key(os.path.dirname(path)) == key
            and (ext or os.path.splitext(path)[1]).lower() in config.IMAGE_EXTENSIONS]


def _day_of(taken: float) -> Optional[str]:
    if taken <= 0:
        return None
    try:
        return datetime.fromtimestamp(taken).strftime("%Y-%m-%d")
    except (ValueError, OSError, OverflowError):
        return None


def list_photos(db: DatabaseManager, folder: str) -> dict:
    """
    フォルダ直下の写真を、撮影日と「もとのフォルダ」つきで返す（新しい順）。

    数千枚になるため、もとのフォルダは homes の番号で返して軽くする。
    """
    root = _library_root(db)
    folder = os.path.normpath(folder.strip())
    if not os.path.isdir(folder) or not path_under_root(folder, root):
        raise ValueError("フォルダが見つからないか、対象フォルダの外にあります")

    db.sync_folder_files_with_relink(folder)
    first_homes = _first_homes(db)
    homes: dict[str, int] = {}
    photos = []
    for fid, _path, name, taken in _rows_in_folder(db, folder):
        home = first_homes.get(fid)
        if home is not None and _norm_key(home) != _norm_key(folder):
            rel = os.path.relpath(home, root) if path_under_root(home, root) else home
            home_no: Optional[int] = homes.setdefault(rel, len(homes))
        else:
            home_no = None
        photos.append({"id": fid, "filename": name, "day": _day_of(taken), "home": home_no})
    return {"folder": folder, "photos": photos, "homes": list(homes)}


# ----------------------------------------------------------------------
# 見本に似た写真
# ----------------------------------------------------------------------
def _load_vectors(db: DatabaseManager, ids: Iterable[int]) -> dict[int, np.ndarray]:
    ids = list(ids)
    found: dict[int, np.ndarray] = {}
    with db.lock:
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            marks = ",".join("?" for _ in chunk)
            for fid, blob in db.conn.execute(
                    f"SELECT file_id, vector FROM file_embeddings WHERE model_name = ? AND dim > 0 "
                    f"AND file_id IN ({marks})", [ai_category_service.MODEL_ID, *chunk]):
                found[int(fid)] = np.frombuffer(blob, dtype=np.float32)
    return found


def _likeness(vectors: np.ndarray, is_sample: np.ndarray, day_no: np.ndarray) -> np.ndarray:
    """
    見本らしさ（+1 に近いほど見本に似ている）を写真ごとに計算する。

    見本とそれ以外を分ける線を引く計算（リッジ回帰）。同じ日の写真はよく似ているので、
    自分と同じ組の日を除いて引いた線で採点し、「見本でない」と教えた写真が不当に低くならないようにする。
    """
    x = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)
    x = np.hstack([x - x.mean(axis=0), np.ones((len(x), 1))])
    # 見本の数が偏っていても、見本とそれ以外を同じ重さで扱う
    weight = np.where(is_sample, 0.5 / is_sample.sum(), 0.5 / (~is_sample).sum())
    target = np.where(is_sample, 1.0, -1.0)
    gram = (x * weight[:, None]).T @ x
    side = x.T @ (weight * target)
    ridge = _RIDGE * np.eye(x.shape[1])
    score = np.zeros(len(x))
    for fold in range(_FOLDS):
        out = day_no % _FOLDS == fold
        if out.any():
            held = x[out] * weight[out, None]
            line = np.linalg.solve(gram - held.T @ x[out] + ridge, side - held.T @ target[out])
            score[out] = x[out] @ line
    return score


def find_similar(
    db: DatabaseManager,
    folder: str,
    sample_ids: list[int],
    destination: Optional[str] = None,
) -> dict:
    """
    フォルダの中から、見本に似た写真を探す。行き先にもう入っている写真も見本に使う。

    戻り値の scores は「似ている」とした写真だけ（点数が高いほど似ている）。見本そのものは入れない。
    """
    rows = _rows_in_folder(db, os.path.normpath(folder.strip()))
    dest_rows = []
    if destination and _norm_key(destination) != _norm_key(folder):
        dest_rows = _rows_in_folder(db, os.path.normpath(destination))
    samples = set(sample_ids) | {row[0] for row in dest_rows}

    vectors = _load_vectors(db, [row[0] for row in rows + dest_rows])
    used = [row for row in rows + dest_rows if row[0] in vectors]
    is_sample = np.array([row[0] in samples for row in used], dtype=bool)
    sample_count = int(is_sample.sum())
    if sample_count < MIN_SAMPLES or sample_count == len(used):
        return {"ready": False, "sample_count": sample_count, "min_samples": MIN_SAMPLES, "scores": {}}

    day_no = np.array([int(row[3] // 86400) for row in used])
    score = _likeness(np.stack([vectors[row[0]] for row in used]).astype(np.float64), is_sample, day_no)
    return {
        "ready": True,
        "sample_count": sample_count,
        "min_samples": MIN_SAMPLES,
        "scores": {row[0]: round(float(s), 3) for row, s, known in zip(used, score, is_sample)
                   if not known and s > LIKELY_SCORE},
    }


# ----------------------------------------------------------------------
# 行き先と移動
# ----------------------------------------------------------------------
def new_folder_path(db: DatabaseManager, name: str, *, exclude_from_ai: bool) -> str:
    """新しく作るフォルダの場所。exclude_from_ai なら、先頭に「自分で作った」印を付ける。"""
    root = default_destination(db)
    if not root:
        raise ValueError("対象フォルダが決まっていません。先にホームで選んでください")
    clean = name.strip()
    if exclude_from_ai:
        for prefix in (USER_FOLDER_PREFIX, AI_FOLDER_PREFIX):
            clean = clean.removeprefix(prefix)
    if not clean.strip(" ."):
        raise ValueError("フォルダの名前を入れてください")
    clean = sanitize_folder_name(clean)
    return os.path.join(root, f"{USER_FOLDER_PREFIX}{clean}" if exclude_from_ai else clean)


def check_destination(db: DatabaseManager, path: str) -> str:
    """行き先として使ってよい場所か確かめる。対象フォルダの外とゴミ箱は使えない。"""
    root = _library_root(db)
    dest = os.path.normpath(path.strip()) if path.strip() else ""
    if not dest or not path_under_root(dest, root):
        raise ValueError("行き先は、対象フォルダの中から選んでください")
    trash = db.get_trash_folder()
    if trash and path_under_root(dest, os.path.normpath(trash)):
        raise ValueError("ゴミ箱は行き先にできません")
    return dest


def move_photos(db: DatabaseManager, file_ids: list[int], destination: str, **callbacks) -> dict:
    """写真を行き先へ移す。戻り値の batch_id で元に戻せる。"""
    label = os.path.basename(destination)
    unique_ids = list(dict.fromkeys(int(fid) for fid in file_ids))
    return move_groups(db, [{"folder": destination, "label": label, "file_ids": unique_ids}],
                       keep_subfolders=False, **callbacks)
