"""スキャン（フォルダ同期）: フォルダを走査して DB に登録する。"""
from __future__ import annotations

import logging
import os
import time
from typing import Iterator, Optional

from src.config import config
from src.database import DatabaseManager
from src.services.callbacks import PercentCallback, StatusCallback, StopCallback
from src.utils import (
    AI_PEOPLE_PREFIX,
    format_eta,
    is_in_skipped_folder,
    is_skipped_dirname,
    path_under_root,
)

logger = logging.getLogger(__name__)


#: 更新日時がこの秒数より大きくずれていたら「中身が変わった写真」とみなす
#: （ドライブの形式によって、日時の細かさが最大 2 秒違うため）
_MTIME_TOLERANCE_SEC = 2.0


def _walk_media(root: str, allowed_exts: set[str], skip_prefix: Optional[str]) -> Iterator[list[str]]:
    """
    対象ファイルのパスを、フォルダ 1 つぶんずつ返す。

    ゴミ箱と、名前が skip_prefix で始まる AI 分類フォルダ、自分で作った印（_MY_）のフォルダには降りない
    （None なら全部見る）。
    """
    for current_root, dirs, files in os.walk(root):
        dirs[:] = [
            d for d in dirs
            if d != config.TRASH_FOLDER_NAME
            and not (skip_prefix and is_skipped_dirname(d, skip_prefix))
        ]
        if config.TRASH_FOLDER_NAME in current_root or (
            skip_prefix and is_in_skipped_folder(os.path.join(current_root, "_"), skip_prefix)
        ):
            continue
        found = []
        for filename in files:
            if os.path.splitext(filename)[1].lower() not in allowed_exts:
                continue
            full_path = os.path.normpath(os.path.join(current_root, filename))
            if config.validate_path(full_path):
                found.append(full_path)
        yield found


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _shared_tail(a: str, b: str) -> int:
    """パスの末尾から数えて、同じ名前が何段続くか（old/x/a.jpg と new/x/a.jpg なら 2）。"""
    count = 0
    for left, right in zip(reversed(_path_key(a).split(os.sep)), reversed(_path_key(b).split(os.sep))):
        if left != right:
            break
        count += 1
    return count


def _find_moved_files(
    db_rows: list[tuple], root: str, disk_by_key: dict[str, str], allowed_exts: set[str], link_keys: set[str]
) -> list[tuple[str, str]]:
    """
    エクスプローラーなど、アプリの外で場所が変わった写真を (前のパス, 今のパス) で返す。

    「記録の場所に無い写真」と「まだ記録が無い写真」のうち、名前・サイズ・更新日時がそろう組を同じ写真とみなす。
    候補が複数あるときは、フォルダ名の並びが近いものから組にする。
    """
    gone: dict[tuple[str, int], list[tuple[str, float]]] = {}
    for path, size, mtime, _status in db_rows:
        key = _path_key(path)
        if key in disk_by_key or not path_under_root(path, root) or os.path.exists(path):
            continue
        gone.setdefault((os.path.basename(key), int(size or 0)), []).append((path, float(mtime or 0)))
    if not gone:
        return []

    names = {name for name, _size in gone}
    known = {_path_key(row[0]) for row in db_rows}
    found: dict[tuple[str, int], list[tuple[str, float]]] = {}
    # AI 分類フォルダへ移した写真も見つけられるよう、ここではモードに関係なく全部のフォルダを見る
    for folder_files in _walk_media(root, allowed_exts, None):
        for path in folder_files:
            key = _path_key(path)
            name = os.path.basename(key)
            if name not in names or key in known or key in link_keys:
                continue
            try:
                st = os.stat(path)
            except OSError:
                continue
            found.setdefault((name, st.st_size), []).append((path, st.st_mtime))

    moves = []
    for name_and_size, old_files in gone.items():
        options = sorted(
            (-_shared_tail(old, new), old, new)
            for old, old_mtime in old_files
            for new, new_mtime in found.get(name_and_size, [])
            if abs(old_mtime - new_mtime) <= _MTIME_TOLERANCE_SEC
        )
        used: set[str] = set()
        for _score, old, new in options:
            if old not in used and new not in used:
                used.update((old, new))
                moves.append((old, new))
    return moves


def _find_changed_files(db_rows: list[tuple], disk_by_key: dict[str, str]) -> list[tuple[str, int, float]]:
    """
    登録したあとに中身が変わった写真を (DB のパス, 今のサイズ, 今の更新日時) で返す。

    解析のときにファイルが見つからなかった写真（外付けドライブが外れていた等）も、
    今は見えているなら含める。含めないと、永久に解析されないままになる。
    """
    changed = []
    for path, size, mtime, status in db_rows:
        if _path_key(path) not in disk_by_key:
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        if (
            status == "missing"
            or st.st_size != int(size or 0)
            or abs(st.st_mtime - float(mtime or 0)) > _MTIME_TOLERANCE_SEC
        ):
            changed.append((path, st.st_size, st.st_mtime))
    return changed


def _records_to_remove(db: DatabaseManager, root: str, disk_by_key: dict[str, str], skip_prefix: str) -> list[str]:
    """
    ディスクから消えた写真の記録（パス）を返す。

    走査しなかったフォルダ（AI 分類済み・自分で作った印つき）の写真は「見つからなかった」だけで、消えたわけではない。
    ここで消すと AI 解析・顔・撮影日時の記録まで失われるので、フォルダごと無くなったときだけ対象にする
    （フォルダが残っていて写真だけ消えた場合は、走査の前の実在確認で整理済み）。
    """
    folder_exists: dict[str, bool] = {}
    gone = []
    for raw_path in db.get_all_files():
        path = os.path.normpath(raw_path)
        if os.path.normcase(path) in disk_by_key or not path_under_root(path, root):
            continue
        if is_in_skipped_folder(path, skip_prefix):
            folder = os.path.dirname(path)
            if folder not in folder_exists:
                folder_exists[folder] = os.path.isdir(folder)
            if folder_exists[folder]:
                continue
        gone.append(raw_path)
    return gone


def run_scan(
    db: DatabaseManager,
    root_path: str,
    status_cb: Optional[StatusCallback] = None,
    percent_cb: Optional[PercentCallback] = None,
    should_stop: Optional[StopCallback] = None,
    include_videos: bool = False,
) -> dict:
    """ファイル走査を実行して DB に新規ファイルを登録する（既定は画像のみ・動画除外で高速化）。"""
    root = os.path.normpath(root_path)
    emit_status = status_cb or (lambda _msg: None)
    emit_percent = percent_cb or (lambda _n: None)
    stopper = should_stop or (lambda: False)
    allowed_exts = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
    skip_prefix = db.ai_exclusion_prefix()

    emit_status(f"フォルダ走査中: {root}")
    disk_files: set[str] = set()

    # 探索フェーズは総数が未知でパーセントを出せないため、
    # 発見件数を時間ベース（約0.4秒毎）で通知して「動いている」ことを見せる。
    last_walk_emit = time.time()
    for folder_files in _walk_media(root, allowed_exts, skip_prefix):
        if stopper():
            return {"stopped": True, "registered": 0}
        disk_files.update(folder_files)
        now = time.time()
        if now - last_walk_emit >= 0.4:
            emit_status(f"フォルダ走査中... 発見 {len(disk_files)} 件")
            last_walk_emit = now

    # 走査中にドライブが外れると「1 枚も無い」ように見え、全記録を消してしまう
    if not os.path.isdir(root):
        raise RuntimeError(f"対象フォルダを読み取れません。ドライブの接続を確認してください: {root}")

    # Windows のパス大文字小文字ゆらぎで誤って削除→再登録されないよう normcase で差分比較する
    disk_by_key = {os.path.normcase(p): p for p in disk_files}
    link_keys = db._link_dest_keys()

    # 場所が変わっただけの写真を先に結び直す。あとにすると「消えた写真」として記録ごと消してしまう
    emit_status("移動された写真を確認中...")
    relinked = db.relink_moved_files(
        _find_moved_files(db.get_scan_snapshot(), root, disk_by_key, allowed_exts, link_keys))

    try:
        emit_status("DB登録パスの実在確認中...")
        n_pruned = db.prune_missing_file_paths(include_trash=True)
        if n_pruned:
            emit_status(f"実在しないパス {n_pruned} 件をDBから削除しました。")
    except Exception as exc:
        logger.error("run_scan prune_missing_file_paths failed: %s", exc, exc_info=True)

    db_rows = db.get_scan_snapshot()
    db_keys = {_path_key(row[0]) for row in db_rows}
    # リンク（近道）は元の写真と同じものなので、新しい写真として登録しない
    new_keys = disk_by_key.keys() - db_keys - link_keys
    new_files = [disk_by_key[k] for k in new_keys]

    emit_status("変更された写真を確認中...")
    changed = db.refresh_changed_files(_find_changed_files(db_rows, disk_by_key))

    missing_files = _records_to_remove(db, root, disk_by_key, skip_prefix)
    removed = len(missing_files)
    if missing_files:
        emit_status(f"削除同期: {removed:,} 件の古い情報を削除中...")
        db.remove_files(set(missing_files))

    changed_note = f" · 移動を反映 {relinked:,} 件" if relinked > 0 else ""
    changed_note += f" · 変更あり {changed:,} 件" if changed > 0 else ""
    total = len(new_files)
    if total == 0:
        if removed > 0 or changed_note:
            emit_status(f"完了: 新規 0 件 / 削除同期 {removed:,} 件{changed_note}（全 {len(disk_files):,} 件）")
        else:
            emit_status(f"最新の状態です（新規写真なし · 全 {len(disk_files):,} 件）")
        db.set_setting("root_path", root)
        emit_percent(100)
        return {"stopped": False, "registered": 0, "removed": removed, "changed": changed, "relinked": relinked,
                "total": len(disk_files)}

    emit_status(f"新規 {total:,} 件を取り込み中...")
    started_at = time.time()
    registered = 0
    for idx, path in enumerate(new_files, 1):
        if stopper():
            return {"stopped": True, "registered": registered, "removed": removed, "changed": changed,
                    "relinked": relinked, "total": len(disk_files)}
        try:
            st = os.stat(path)
            inserted = db.insert_file(path, st.st_size, os.path.getmtime(path))
            if inserted:
                registered += 1
            if config.LOW_LOAD_MODE:
                time.sleep(config.LOW_LOAD_SLEEP_TIME)
            if idx % config.PROGRESS_UPDATE_INTERVAL_SCAN == 0 or idx == total:
                percent = int((idx / total) * 100)
                emit_percent(percent)
                elapsed = time.time() - started_at
                remain = (total - idx) / (idx / elapsed) if idx and elapsed > 0 else 0
                emit_status(f"新規登録中: {idx:,}/{total:,} 残り{format_eta(remain)}")
        except Exception as exc:
            logger.error("run_scan failed for path %s: %s", path, exc, exc_info=True)

    db.set_setting("root_path", root)
    removed_note = f" · 削除同期 {removed:,} 件" if removed > 0 else ""
    emit_status(f"完了: 新規 {registered:,} 件を追加しました（全 {len(disk_files):,} 件{removed_note}{changed_note}）")
    emit_percent(100)
    return {"stopped": False, "registered": registered, "removed": removed, "changed": changed,
            "relinked": relinked, "total": len(disk_files)}


def count_disk_files(root_path: str, include_videos: bool = False, include_ai_folders: bool = False) -> int:
    """フォルダ配下の対象拡張子ファイル数をカウントする（DB登録は行わない、事前確認用）。"""
    allowed_exts = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
    skip_prefix = AI_PEOPLE_PREFIX if include_ai_folders else config.AI_FOLDER_PREFIX
    return sum(len(files) for files in _walk_media(os.path.normpath(root_path), allowed_exts, skip_prefix))
