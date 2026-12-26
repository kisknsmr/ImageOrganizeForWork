"""鍵付きフォルダ: 写真をしまう・元の場所へ戻す。"""
from __future__ import annotations

import base64
import logging
import os
import uuid
from typing import Iterator, Optional

import pyrage

from src.config import config
from src.database import DatabaseManager
from src.image_formats import render_jpeg
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate
from src.utils import VAULT_FOLDER_NAME, path_under_root, unique_path

from . import crypto
from .crypto import VaultError
from .vault import Vault, VaultSession

logger = logging.getLogger(__name__)

_IN_USE = "ほかのアプリで使用中のため、しまえませんでした"


def _key_of(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _files_by_size(folders: list[str], sizes: set[int]) -> Iterator[tuple[int, str]]:
    """folders の中（下の階層も全部）から、大きさが sizes のどれかと同じファイルを探す。"""
    waiting = [f for f in folders if not any(f != g and path_under_root(f, g) for g in folders)]
    while waiting:
        try:
            with os.scandir(waiting.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name != VAULT_FOLDER_NAME:
                            waiting.append(entry.path)
                    elif entry.is_file() and entry.stat().st_size in sizes:
                        yield entry.stat().st_size, entry.path
        except OSError:
            continue


def find_copies(db: DatabaseManager, file_ids: list[int]) -> dict[int, list[str]]:
    """
    選んだ写真とまったく同じ中身のファイルを、写真のフォルダ・人物フォルダ・ゴミ箱から探す。

    1 枚だけしまっても、人物フォルダなどに同じ写真が残っていると見えてしまうため。
    名前は見ない。大きさが同じものだけ、中身を比べる。
    """
    chosen: dict[int, tuple[str, int]] = {}
    for fid in dict.fromkeys(file_ids):
        row = db.get_file_by_id(fid)
        if row and os.path.isfile(row["path"]):
            chosen[fid] = (row["path"], os.path.getsize(row["path"]))
    places = [db.get_setting("root_path"), db.get_trash_folder(), *db.list_people_folders()]
    folders = list({_key_of(p): os.path.normpath(p) for p in places if p and os.path.isdir(p)}.values())
    same_size: dict[int, list[str]] = {}
    for size, path in _files_by_size(folders, {size for _path, size in chosen.values()}):
        same_size.setdefault(size, []).append(path)

    digests: dict[str, str] = {}

    def digest(path: str) -> str:
        if path not in digests:
            try:
                digests[path] = crypto.file_digest(path)
            except OSError:
                digests[path] = f"読めない: {path}"
        return digests[path]

    copies = {}
    for fid, (path, size) in chosen.items():
        others = [other for other in same_size.get(size, []) if _key_of(other) != _key_of(path)]
        copies[fid] = [other for other in others if digest(other) == digest(path)]
    return copies


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except PermissionError:
        if os.access(path, os.W_OK):
            raise
        os.chmod(path, 0o666)  # 読み取り専用の印が付いている写真
        os.remove(path)


def _describe(db: DatabaseManager, row: dict) -> dict:
    """元に戻すときに要る情報。写真と同じく、暗号化して置く。"""
    path = row["path"]
    thumb = db.get_thumbnail(row["id"])
    if row["content_type"] != "video":
        try:
            thumb = render_jpeg(path, config.WEB_THUMBNAIL_SIZE)
        except Exception:  # 開けない写真でも、しまうことはできる
            logger.info("vault: 縮小画像を作れない写真をしまいます id=%s", row["id"])
    st = os.stat(path)
    return {
        "filename": os.path.basename(path), "path": path, "size": st.st_size, "mtime": st.st_mtime,
        "content_type": row["content_type"], "status": row["status"], "triage_status": row.get("triage_status"),
        "taken_at": db.get_taken_at(row["id"]), "thumbnail": base64.b64encode(thumb).decode() if thumb else None,
    }


def _put_one(vault: Vault, db: DatabaseManager, row: dict, copies: list[str]) -> tuple[list[str], list[str]]:
    """
    1 枚しまう。(消したファイル, 消せなかった同じ写真) を返す。

    暗号化 → 読み戻して一致を確認 → 元の写真を消す → 記録の跡を消す、の順。
    どこで失敗しても、元の写真か、確かめ済みの暗号化した写真の、どちらかは必ず残る。
    """
    path = row["path"]
    before = os.stat(path)
    info = _describe(db, row)
    uid = vault.store(path, info)
    try:
        after = os.stat(path)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise VaultError("しまっている間に写真が変わったため、やめました")
        db.start_forgetting([path, *copies])
        _remove(path)
    except (OSError, VaultError):
        vault.discard(uid)
        raise
    vault.remember(uid, info)
    removed, left = [path], []
    for copy in copies:
        try:
            if crypto.file_digest(copy) == info["sha256"]:
                _remove(copy)
                removed.append(copy)
        except FileNotFoundError:
            removed.append(copy)
        except OSError:
            left.append(copy)
    db.forget_files(removed)
    return removed, left


def put_photos(
    vault: Vault,
    db: DatabaseManager,
    file_ids: list[int],
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """写真を鍵付きフォルダへしまう。同じ写真のコピーも消す。閉じたままでもできる。"""
    emit = status_cb or (lambda _msg: None)
    vault.public()  # 1 枚も始めないうちに、置き場所と鍵を確かめる
    db.finish_forgetting()
    emit("同じ写真がほかにないか確認中...")
    copies = find_copies(db, file_ids)
    ids = list(dict.fromkeys(file_ids))
    gone: set[str] = set()
    failed: list[dict] = []
    copies_left: list[str] = []
    done = copy_count = 0
    stopped = False
    chosen = {_key_of(row["path"]) for row in map(db.get_file_by_id, ids) if row}
    try:
        for n, fid in enumerate(ids, 1):
            if wait_if_paused:
                wait_if_paused()
            if should_stop and should_stop():
                stopped = True
                break
            row = db.get_file_by_id(fid)
            if row is None and fid in copies:
                done += 1  # 先にしまった写真と、まったく同じ写真だった
                continue
            try:
                if row is None or not os.path.isfile(row["path"]):
                    raise VaultError("写真が見つかりません")
                removed, left = _put_one(vault, db, row, [c for c in copies[fid] if _key_of(c) not in gone])
            except VaultError as exc:
                failed.append({"id": fid, "reason": str(exc)})
            except PermissionError:
                failed.append({"id": fid, "reason": _IN_USE})
            except (OSError, pyrage.EncryptError, pyrage.DecryptError) as exc:
                logger.error("vault: しまえませんでした id=%s: %s", fid, type(exc).__name__)
                failed.append({"id": fid, "reason": "ディスクに書き込めませんでした"})
            else:
                gone.update(map(_key_of, removed))
                copies_left += left
                done += 1
                copy_count += sum(_key_of(path) not in chosen for path in removed)
            emit(f"しまっています... {n:,} / {len(ids):,} 枚")
            if progress_cb:
                progress_cb(n, len(ids))
    finally:
        db.wipe_forgotten()
    note = f"（同じ写真 {copy_count:,} 枚も消しました）" if copy_count else ""
    if failed:
        reasons = "・".join(dict.fromkeys(f["reason"] for f in failed))
        note += f"。{len(failed):,} 枚はしまえず、元のままです（{reasons}）"
    if copies_left:
        folders = "・".join(dict.fromkeys(os.path.basename(os.path.dirname(p)) for p in copies_left))
        note += f"。同じ写真が {len(copies_left):,} 枚、使用中で消せずに残っています（{folders}）"
    emit(f"{done:,} 枚を鍵付きフォルダへしまいました{note}")
    return {"done": done, "failed": failed, "copies": copy_count, "copies_left": copies_left, "stopped": stopped}


def _restore_one(session: VaultSession, db: DatabaseManager, item_id: int) -> None:
    info = session.info(item_id)
    folder, name = os.path.split(info["path"])
    os.makedirs(folder, exist_ok=True)
    temp = os.path.join(folder, f"_psx_{uuid.uuid4().hex}.tmp")
    try:
        if session.unseal_to(item_id, temp) != info["sha256"]:
            raise VaultError("写真の中身が、しまったときと違います")
        os.utime(temp, (info["mtime"], info["mtime"]))
        dest = info["path"]
        if os.path.exists(dest) and crypto.file_digest(dest) == info["sha256"]:
            os.remove(temp)  # もう同じ写真がある
        else:
            dest = unique_path(folder, name, taken=lambda path: bool(db.get_file_id_by_path(path)))
            os.rename(temp, dest)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    st = os.stat(dest)
    db.insert_file(dest, st.st_size, st.st_mtime)
    fid = db.get_file_id_by_path(dest)
    if fid:
        db.restore_marks(fid, info.get("status"), info.get("triage_status"))
        thumb = session.thumbnail(item_id)
        if thumb:
            db.save_thumbnail(fid, thumb)
    session.forget(item_id)


def restore_photos(
    session: VaultSession,
    db: DatabaseManager,
    item_ids: list[int],
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """鍵付きフォルダの写真を、元の場所へ戻す。戻して中身を確かめてから、暗号化したほうを消す。"""
    emit = status_cb or (lambda _msg: None)
    ids = list(dict.fromkeys(item_ids))
    failed: list[dict] = []
    done = 0
    stopped = False
    for n, item_id in enumerate(ids, 1):
        if wait_if_paused:
            wait_if_paused()
        if should_stop and should_stop():
            stopped = True
            break
        try:
            _restore_one(session, db, item_id)
            done += 1
        except VaultError as exc:
            failed.append({"id": item_id, "reason": str(exc)})
        except pyrage.DecryptError:
            failed.append({"id": item_id, "reason": "ファイルが壊れていて、開けませんでした"})
        except OSError as exc:
            logger.error("vault: 戻せませんでした: %s", type(exc).__name__)
            failed.append({"id": item_id, "reason": "元の場所に書き込めませんでした"})
        emit(f"元の場所へ戻しています... {n:,} / {len(ids):,} 枚")
        if progress_cb:
            progress_cb(n, len(ids))
    note = f"。{len(failed):,} 枚は戻せず、鍵付きフォルダに残っています" if failed else ""
    emit(f"{done:,} 枚を元の場所へ戻しました{note}")
    return {"done": done, "failed": failed, "stopped": stopped}
