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
    VAULT_FOLDER_NAME,
    format_eta,
    is_in_ai_folder,
    is_in_skipped_folder,
    path_under_root,
)

logger = logging.getLogger(__name__)


#: 更新日時がこの秒数より大きくずれていたら「中身が変わった写真」とみなす
#: （ドライブの形式によって、日時の細かさが最大 2 秒違うため）
_MTIME_TOLERANCE_SEC = 2.0


def _walk_media(root: str, allowed_exts: set[str], skip_people: bool = True) -> Iterator[list[str]]:
    """
    対象ファイルのパスを、フォルダ 1 つぶんずつ返す。

    仕分け済み（_AI_・_MY_）のフォルダも見る。見ないのは、ゴミ箱・鍵付きフォルダと、同じ写真への近道を置く人物フォルダだけ。
    """
    for current_root, dirs, files in os.walk(root):
        dirs[:] = [
            d for d in dirs
            if d not in (config.TRASH_FOLDER_NAME, VAULT_FOLDER_NAME)
            and not (skip_people and d.startswith(AI_PEOPLE_PREFIX))
        ]
        if config.TRASH_FOLDER_NAME in current_root or (
            skip_people and is_in_ai_folder(os.path.join(current_root, "_"), AI_PEOPLE_PREFIX)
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
    # 人物フォルダへ移した写真も見つけられるよう、ここでは全部のフォルダを見る
    for folder_files in _walk_media(root, allowed_exts, skip_people=False):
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


def _folder_stats(folder: str) -> dict[str, tuple[int, float]]:
    """フォルダの中のファイルの {名前: (サイズ, 更新日時)}。1 枚ずつ調べるより、ずっと速い。"""
    try:
        with os.scandir(folder) as entries:
            return {os.path.normcase(e.name): (e.stat().st_size, e.stat().st_mtime) for e in entries if e.is_file()}
    except OSError:
        return {}


def _find_changed_files(db_rows: list[tuple], disk_by_key: dict[str, str]) -> list[tuple[str, int, float]]:
    """
    登録したあとに中身が変わった写真を (DB のパス, 今のサイズ, 今の更新日時) で返す。

    解析のときにファイルが見つからなかった写真（外付けドライブが外れていた等）も、
    今は見えているなら含める。含めないと、永久に解析されないままになる。
    """
    def differs(now: tuple[int, float], size, mtime) -> bool:
        return now[0] != int(size or 0) or abs(now[1] - float(mtime or 0)) > _MTIME_TOLERANCE_SEC

    changed = []
    folders: dict[str, dict[str, tuple[int, float]]] = {}
    for path, size, mtime, status in db_rows:
        key = _path_key(path)
        if key not in disk_by_key:
            continue
        folder, name = os.path.split(key)
        if folder not in folders:
            folders[folder] = _folder_stats(folder)
        listed = folders[folder].get(name)
        if status != "missing" and listed and not differs(listed, size, mtime):
            continue
        # 一覧の値は古いことがある（近道のある写真など）ので、違って見えたものだけ本体を調べ直す
        try:
            st = os.stat(path)
        except OSError:
            continue
        if status == "missing" or differs((st.st_size, st.st_mtime), size, mtime):
            changed.append((path, st.st_size, st.st_mtime))
    return changed


def _new_photos(db_rows: list[tuple], disk_by_key: dict[str, str], link_keys: set[str]) -> list[str]:
    """
    まだ記録が無い写真のパスを返す。近道（リンク）は元の写真と同じものなので含めない。

    フォルダの名前を手で変えると近道の場所が記録と合わなくなるため、中身が登録済みの写真と
    同じ実体かどうかも確かめる。
    """
    new_keys = disk_by_key.keys() - {_path_key(row[0]) for row in db_rows} - link_keys
    if not db_rows:
        return [disk_by_key[k] for k in new_keys]
    by_size: dict[int, list[str]] = {}
    for path, size, _mtime, _status in db_rows:
        by_size.setdefault(int(size or 0), []).append(path)

    def is_link_to_known(path: str) -> bool:
        try:
            st = os.stat(path)
            return st.st_nlink > 1 and any(
                os.path.exists(known) and os.path.samefile(path, known) for known in by_size.get(st.st_size, ()))
        except OSError:
            return False

    return [disk_by_key[k] for k in new_keys if not is_link_to_known(disk_by_key[k])]


def _count_photos(db_rows: list[tuple], disk_by_key: dict[str, str], new_files: list[str]) -> int:
    """フォルダにある写真の数。まだ記録が無い近道は、元の写真と同じものなので数えない。"""
    return len(disk_by_key.keys() & {_path_key(row[0]) for row in db_rows}) + len(new_files)


def _missing_photos(db_rows: list[tuple], root: str, disk_by_key: dict[str, str]) -> list[str]:
    """記録はあるのに、その場所に実物が無い写真のパスを返す。"""
    return [
        path for path, _size, _mtime, _status in db_rows
        if _path_key(path) not in disk_by_key and path_under_root(path, root) and not os.path.exists(path)
    ]


def _records_to_remove(db: DatabaseManager, root: str, disk_by_key: dict[str, str]) -> list[str]:
    """
    ディスクから消えた写真の記録（パス）を返す。

    仕分け済み（_AI_・_MY_・人物）のフォルダでは、今回数えなかっただけの写真（動画や人物フォルダの中身）を
    消えたと見なさないよう、実物が無いことを確かめる。消すと AI 解析・顔・撮影日時の記録まで失われる。
    """
    gone = []
    for raw_path in db.get_all_files():
        path = os.path.normpath(raw_path)
        if os.path.normcase(path) in disk_by_key or not path_under_root(path, root):
            continue
        if is_in_skipped_folder(path) and os.path.exists(path):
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
    auto: bool = False,
) -> dict:
    """
    ファイル走査を実行して DB に新規ファイルを登録する（既定は画像のみ・動画除外で高速化）。

    auto はアプリを開いたときの自動の取り込み。追加と、移された写真の場所の直しだけをする。
    写真を一時的に外へ出しただけのことがあるので、見つからない写真の記録は消さずに数だけ返す。
    """
    root = os.path.normpath(root_path)
    emit_status = status_cb or (lambda _msg: None)
    emit_percent = percent_cb or (lambda _n: None)
    stopper = should_stop or (lambda: False)
    allowed_exts = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS

    emit_status(f"フォルダ走査中: {root}")
    disk_files: set[str] = set()

    # 探索フェーズは総数が未知でパーセントを出せないため、
    # 発見件数を時間ベース（約0.4秒毎）で通知して「動いている」ことを見せる。
    last_walk_emit = time.time()
    for folder_files in _walk_media(root, allowed_exts):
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

    if not auto:
        try:
            emit_status("DB登録パスの実在確認中...")
            n_pruned = db.prune_missing_file_paths(include_trash=True)
            if n_pruned:
                emit_status(f"実在しないパス {n_pruned} 件をDBから削除しました。")
        except Exception as exc:
            logger.error("run_scan prune_missing_file_paths failed: %s", exc, exc_info=True)

    db_rows = db.get_scan_snapshot()
    new_files = _new_photos(db_rows, disk_by_key, link_keys)

    emit_status("変更された写真を確認中...")
    changed = db.refresh_changed_files(_find_changed_files(db_rows, disk_by_key))

    removed = missing = 0
    if auto:
        missing = len(_missing_photos(db_rows, root, disk_by_key))
    else:
        missing_files = _records_to_remove(db, root, disk_by_key)
        removed = len(missing_files)
        if missing_files:
            emit_status(f"削除同期: {removed:,} 件の古い情報を削除中...")
            db.remove_files(set(missing_files))
    on_disk = _count_photos(db_rows, disk_by_key, new_files)
    summary = {"removed": removed, "changed": changed, "relinked": relinked, "missing": missing,
               "auto": auto, "total": on_disk}

    changed_note = f" · 移動を反映 {relinked:,} 件" if relinked > 0 else ""
    changed_note += f" · 変更あり {changed:,} 件" if changed > 0 else ""
    changed_note += f" · 見つからない写真 {missing:,} 件（記録は残しています）" if missing > 0 else ""
    total = len(new_files)
    if total == 0:
        if removed > 0 or changed_note:
            emit_status(f"完了: 新規 0 件 / 削除同期 {removed:,} 件{changed_note}（全 {on_disk:,} 件）")
        else:
            emit_status(f"最新の状態です（新規写真なし · 全 {on_disk:,} 件）")
        db.set_setting("root_path", root)
        emit_percent(100)
        return {"stopped": False, "registered": 0, **summary}

    emit_status(f"新規 {total:,} 件を取り込み中...")
    started_at = time.time()
    registered = 0
    for idx, path in enumerate(new_files, 1):
        if stopper():
            return {"stopped": True, "registered": registered, **summary}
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
    emit_status(f"完了: 新規 {registered:,} 件を追加しました（全 {on_disk:,} 件{removed_note}{changed_note}）")
    emit_percent(100)
    return {"stopped": False, "registered": registered, **summary}


def compare_with_disk(db: DatabaseManager, root_path: str, include_videos: bool = False) -> dict:
    """
    ライブラリの記録と、実際のフォルダを見比べる（記録は変えない）。

    枚数の差だけでは、手で移した写真（1 枚増えて 1 枚減る）に気づけないので、1 枚ずつ突き合わせる。
    """
    root = os.path.normpath(root_path)
    allowed_exts = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
    disk_by_key = {os.path.normcase(p): p for files in _walk_media(root, allowed_exts) for p in files}
    db_rows = [row for row in db.get_scan_snapshot() if path_under_root(row[0], root)]
    new_files = _new_photos(db_rows, disk_by_key, db._link_dest_keys())
    return {
        "disk_count": _count_photos(db_rows, disk_by_key, new_files),
        "new_on_disk": len(new_files),
        "missing_on_disk": len(_missing_photos(db_rows, root, disk_by_key)),
    }
