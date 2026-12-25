"""人物（顔）: 同じ人の統合と、その取り消し。作ってある人物フォルダの中身も一緒にまとめる。"""
from __future__ import annotations

import logging
import os
from typing import Optional

from src.database import DatabaseManager
from src.services.organize_service import sanitize_folder_name
from src.utils import AI_PEOPLE_PREFIX, ensure_ai_folder_name, move_without_overwrite

logger = logging.getLogger(__name__)


def person_folder_name(name: str) -> str:
    return ensure_ai_folder_name(sanitize_folder_name(name.strip()), AI_PEOPLE_PREFIX)


def merge_people(db: DatabaseManager, target_person_id: int, source_person_ids: list[int]) -> dict:
    """
    source の人たちを target の人にまとめる。人物フォルダを作ってあれば、中身も target のフォルダへ移す。

    人が見つからないときは LookupError。フォルダの中で動かすのは、アプリが置いたファイルだけ。
    """
    merge = db.record_people_merge(target_person_id, source_person_ids)
    if merge is None:
        raise LookupError("person not found")
    files: list[list] = []
    new_folders: list[str] = []
    failed = 0
    try:
        for source in merge["sources"]:
            for folder in source["folders"]:
                failed += _join_folder(db, merge, source, folder, files, new_folders)
    finally:
        # 途中で止まっても、動かした分は元に戻せるようにする
        db.save_people_merge_files(merge["id"], files, new_folders)
    return {
        "merge_id": merge["id"],
        "merged_faces": merge["merged_faces"],
        "moved_files": len(files),
        "failed_files": failed,
    }


def _join_folder(
    db: DatabaseManager, merge: dict, source: dict, folder: str, files: list[list], new_folders: list[str]
) -> int:
    """source の人物フォルダの中身を、統合先のフォルダへ移す。移せなかった数を返す。"""
    if not os.path.isdir(folder):
        return 0
    target_id = merge["target_person_id"]
    parent = os.path.dirname(folder)
    known = [f for f in db.get_person_folders(target_id) if os.path.isdir(f)]
    same_place = [f for f in known if os.path.normcase(os.path.dirname(f)) == os.path.normcase(parent)]
    dest = (same_place or known or [os.path.join(parent, person_folder_name(merge["target_name"]))])[0]
    if dest not in known:
        db.add_person_folder(target_id, dest)
        new_folders.append(dest)
    if os.path.normcase(dest) == os.path.normcase(folder):
        return 0

    contents = db.get_person_folder_files(folder)
    if db.is_folder_of_other_person(folder, [target_id]):
        # 同じ名前の別の人と共有しているフォルダ。この人が写っている写真だけを移す
        own = {face["file_id"] for face in map(db.get_face_by_id, source["face_ids"]) if face}
        contents = [item for item in contents if item[1] in own]
    os.makedirs(dest, exist_ok=True)
    failed = 0
    for kind, file_id, path in contents:
        moved = _move_link(db, path, dest) if kind == "link" else _move_photo(db, file_id, path, dest)
        if moved is None:
            failed += os.path.exists(path)
        else:
            files.append([moved[0], file_id, path, moved[1]])
    _remove_if_empty(folder)
    return failed


def _move_link(db: DatabaseManager, path: str, folder: str) -> Optional[tuple[str, str]]:
    """近道（リンク・コピー）を移す。同じ写真の近道がもうあれば、重複する側だけを消す。"""
    if not os.path.exists(path):
        return None
    try:
        twin = find_link(path, folder)
        if twin:
            os.remove(path)
            return "dropped", twin
        dest = move_without_overwrite(path, folder)
    except OSError as exc:
        logger.error("merge: link move failed %s: %s", path, exc)
        return None
    db.update_move_destination(path, dest)
    return "link", dest


def _move_photo(db: DatabaseManager, file_id: int, path: str, folder: str) -> Optional[tuple[str, str]]:
    dest = db.move_file_returning_dest(file_id, path, folder)
    if dest is None:
        return None
    db.update_move_destination(path, dest)
    return "moved", dest


def find_link(path: str, folder: str) -> Optional[str]:
    """folder の中にある、path と同じ実体のファイル（同じ名前か、名前の後ろに番号が付いたもの）を探す。"""
    base, ext = os.path.splitext(os.path.basename(path))
    number = 0
    while True:
        candidate = os.path.join(folder, f"{base}_{number}{ext}" if number else f"{base}{ext}")
        if not os.path.exists(candidate):
            return None
        if os.path.samefile(path, candidate):
            return candidate
        number += 1


def undo_people_merge(db: DatabaseManager, merge_id: int) -> dict:
    """
    統合を元に戻す。人物フォルダへ移した分も、元のフォルダへ返す。

    記録が無ければ LookupError、統合先がさらに別の人へ統合されていれば ValueError。
    """
    merge = db.get_people_merge(merge_id)
    if merge is None:
        raise LookupError("merge not found")
    if not merge["can_undo"]:
        raise ValueError("later merge must be undone first")

    returned = failed = 0
    for kind, file_id, before, after in reversed(merge["files"]):
        result = _return_file(db, kind, file_id, before, after)
        returned += result is True
        failed += result is False
    restored_faces = db.undo_people_merge_rows(merge_id)

    for source in merge["sources"]:
        for folder in source["folders"]:
            if os.path.isdir(folder):
                db.add_person_folder(source["id"], folder)
    gone = [folder for folder in merge["new_folders"] if _remove_if_empty(folder)]
    db.forget_person_folders(gone)
    return {"restored_faces": restored_faces, "returned_files": returned, "failed_files": failed}


def _return_file(db: DatabaseManager, kind: str, file_id: int, before: str, after: str) -> Optional[bool]:
    """1 つ戻す。統合のあとで取り消しや移動があり、戻すものがもう無いときは None。"""
    try:
        if kind == "moved":
            row = db.get_file_by_id(file_id)
            if not row or os.path.normcase(row["path"]) != os.path.normcase(after):
                return None
            if not db.restore_moved_file(file_id, after, before):
                return False
            db.update_move_destination(after, db.get_file_by_id(file_id)["path"])
            return True
        if kind == "dropped":
            if not db.has_link_record(before) or not os.path.exists(after) or os.path.exists(before):
                return None
            os.makedirs(os.path.dirname(before), exist_ok=True)
            os.link(after, before)
            return True
        if not db.has_link_record(after) or not os.path.exists(after):
            return None
        os.makedirs(os.path.dirname(before), exist_ok=True)
        dest = move_without_overwrite(after, os.path.dirname(before), os.path.basename(before))
        db.update_move_destination(after, dest)
        return True
    except OSError as exc:
        logger.error("undo merge failed %s -> %s: %s", after, before, exc)
        return False


def _remove_if_empty(folder: str) -> bool:
    try:
        if os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)
    except OSError as exc:
        logger.warning("could not remove %s: %s", folder, exc)
    return not os.path.isdir(folder)
