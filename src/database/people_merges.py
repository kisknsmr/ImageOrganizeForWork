"""DatabaseManager の部品: 人物の統合の記録（元に戻す）・人物フォルダの場所・「別人」の答え。"""
import json
import logging
import os
import sqlite3
import time
from typing import Iterable, List, Optional, Set, Tuple

from src.utils import AI_PEOPLE_PREFIX

from .base import DatabaseBase

logger = logging.getLogger(__name__)

#: 再グルーピングで作り直さない人。名前を付けた人・非表示の人・統合した人・フォルダを作った人
KEPT_PERSON = """(is_named = 1 OR ignored = 1
    OR id IN (SELECT target_person_id FROM people_merges)
    OR id IN (SELECT person_id FROM people_folders))"""


def first_free_name(used: Set[str]) -> str:
    """「人物_01」から順に見て、まだ使っていない名前を返す。"""
    number = 1
    while f"人物_{number:02d}" in used:
        number += 1
    return f"人物_{number:02d}"


class PeopleMergesMixin(DatabaseBase):
    """人物の統合の記録・人物フォルダの場所・「別人」の答え"""

    # ------------------------------------------------------------------
    # 統合と、その取り消し
    # ------------------------------------------------------------------
    def merge_people(self, target_person_id: int, source_person_ids: List[int]) -> int:
        """複数の人物クラスタを target_person_id へ統合し、移した顔の数を返す。"""
        merge = self.record_people_merge(target_person_id, source_person_ids)
        return merge["merged_faces"] if merge else 0

    def record_people_merge(self, target_person_id: int, source_person_ids: Iterable[int]) -> Optional[dict]:
        """統合して、元に戻すための記録を残す。人が見つからないときは何もせず None を返す。"""
        target_id = int(target_person_id)
        sources = sorted({int(pid) for pid in source_person_ids} - {target_id})
        with self.lock:
            target = self.conn.execute("SELECT name FROM people WHERE id = ?", (target_id,)).fetchone()
            people = [self._person_snapshot(pid) for pid in sources]
            if target is None or not people or None in people:
                return None
            detail = {"target_name": target[0], "sources": people, "files": [], "new_folders": []}
            try:
                merge_id = self.conn.execute(
                    "INSERT INTO people_merges (target_person_id, created_at, detail) VALUES (?, ?, ?)",
                    (target_id, time.time(), json.dumps(detail, ensure_ascii=False))).lastrowid
                keys = [(pid,) for pid in sources]
                self.conn.executemany(
                    "UPDATE faces SET person_id = ? WHERE person_id = ?", [(target_id, pid) for pid in sources])
                self.conn.executemany("DELETE FROM people_folders WHERE person_id = ?", keys)
                self.conn.executemany("DELETE FROM people WHERE id = ?", keys)
                self.conn.commit()
            except sqlite3.Error:
                self.conn.rollback()
                raise
        return {"id": merge_id, "target_person_id": target_id, **detail,
                "merged_faces": sum(len(p["face_ids"]) for p in people)}

    def _person_snapshot(self, person_id: int) -> Optional[dict]:
        row = self.conn.execute(
            """SELECT id, name, is_named, ignored, representative_face_id, created_at
               FROM people WHERE id = ?""", (person_id,)).fetchone()
        if row is None:
            return None
        faces = self.conn.execute("SELECT id FROM faces WHERE person_id = ?", (person_id,)).fetchall()
        keys = ("id", "name", "is_named", "ignored", "representative_face_id", "created_at")
        return {**dict(zip(keys, row)), "face_ids": [f[0] for f in faces],
                "folders": self.get_person_folders(person_id)}

    def save_people_merge_files(self, merge_id: int, files: List[list], new_folders: List[str]) -> None:
        """統合に合わせて動かした人物フォルダの中身を、元に戻せるように記録する。"""
        with self.lock:
            merge = self.get_people_merge(merge_id)
            if merge is None:
                return
            detail = {k: merge[k] for k in ("target_name", "sources")}
            self.conn.execute(
                "UPDATE people_merges SET detail = ? WHERE id = ?",
                (json.dumps({**detail, "files": files, "new_folders": new_folders}, ensure_ascii=False), merge_id))
            self.conn.commit()

    def get_people_merge(self, merge_id: int) -> Optional[dict]:
        with self.lock:
            row = self.conn.execute(
                "SELECT target_person_id, created_at, detail FROM people_merges WHERE id = ?", (merge_id,)).fetchone()
            if row is None:
                return None
            now = self.conn.execute("SELECT name FROM people WHERE id = ?", (row[0],)).fetchone()
        merge = {"id": merge_id, "target_person_id": row[0], "created_at": row[1], **json.loads(row[2])}
        # 統合先が、さらに別の人へ統合されている間は戻せない（新しい統合から順に戻す）
        merge["can_undo"] = now is not None
        merge["target_name"] = now[0] if now else merge["target_name"]
        return merge

    def list_people_merges(self, limit: int = 20) -> List[dict]:
        """これまでの統合を、新しい順に返す。"""
        with self.lock:
            ids = [r[0] for r in self.conn.execute(
                "SELECT id FROM people_merges ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
            merges = [self.get_people_merge(merge_id) for merge_id in ids]
        return [{
            "id": m["id"],
            "created_at": m["created_at"],
            "target_name": m["target_name"],
            "source_names": [p["name"] for p in m["sources"]],
            "face_count": sum(len(p["face_ids"]) for p in m["sources"]),
            "file_count": len(m["files"]),
            "can_undo": m["can_undo"],
        } for m in merges if m]

    def undo_people_merge_rows(self, merge_id: int) -> int:
        """統合された人を、元の番号・名前・顔で作り直す。戻した顔の数を返す。"""
        merge = self.get_people_merge(merge_id)
        if merge is None or not merge["can_undo"]:
            return 0
        restored = 0
        with self.lock:
            try:
                used = self.get_used_person_names()
                for p in merge["sources"]:
                    # 統合している間に、同じ番号の名前が新しいグループに付いていることがある
                    name = first_free_name(used) if p["name"] in used and not p["is_named"] else p["name"]
                    used.add(name)
                    self.conn.execute(
                        """INSERT INTO people (id, name, is_named, ignored, representative_face_id, created_at)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (p["id"], name, p["is_named"], p["ignored"], p["representative_face_id"], p["created_at"]))
                    restored += self.conn.executemany(
                        "UPDATE faces SET person_id = ? WHERE id = ? AND person_id = ?",
                        [(p["id"], face_id, merge["target_person_id"]) for face_id in p["face_ids"]]).rowcount
                self.conn.execute("DELETE FROM people_merges WHERE id = ?", (merge_id,))
                self.conn.commit()
            except sqlite3.Error:
                self.conn.rollback()
                raise
        return restored

    def get_used_person_names(self) -> Set[str]:
        """今いる人の名前と、作ってある人物フォルダの名前。新しいグループには使わない。"""
        with self.lock:
            names = {r[0] for r in self.conn.execute("SELECT name FROM people").fetchall()}
        return names | self.get_person_folder_names()

    # ------------------------------------------------------------------
    # 人物フォルダの場所
    # ------------------------------------------------------------------
    def get_person_folders(self, person_id: int) -> List[str]:
        with self.lock:
            return [r[0] for r in self.conn.execute(
                "SELECT folder FROM people_folders WHERE person_id = ? ORDER BY rowid", (person_id,)).fetchall()]

    def get_person_folder_names(self) -> Set[str]:
        """作ってある人物フォルダの名前（先頭の印を除く）。別の人に同じ名前を付けると、写真が混ざる。"""
        with self.lock:
            folders = self.conn.execute("SELECT folder FROM people_folders").fetchall()
        return {os.path.basename(f[0]).removeprefix(AI_PEOPLE_PREFIX) for f in folders}

    def add_person_folder(self, person_id: int, folder: str) -> None:
        with self.lock:
            self.conn.execute(
                """INSERT OR IGNORE INTO people_folders (person_id, folder)
                   SELECT id, ? FROM people WHERE id = ?""", (os.path.normpath(folder), person_id))
            self.conn.commit()

    def forget_person_folders(self, folders: Iterable[str]) -> None:
        with self.lock:
            self.conn.executemany(
                "DELETE FROM people_folders WHERE folder = ?", [(os.path.normpath(f),) for f in folders])
            self.conn.commit()

    def is_folder_of_other_person(self, folder: str, person_ids: Iterable[int]) -> bool:
        """同じ名前の人が 2 人いると、1 つのフォルダを共有していることがある。"""
        with self.lock:
            owners = {r[0] for r in self.conn.execute(
                "SELECT person_id FROM people_folders WHERE folder = ?", (os.path.normpath(folder),)).fetchall()}
        return bool(owners - set(person_ids))

    def get_person_folder_files(self, folder: str) -> List[Tuple[str, int, str]]:
        """人物フォルダの中の、アプリが置いたファイル [(link か moved, 写真の番号, パス)]。"""
        home = os.path.normcase(os.path.normpath(folder))
        with self.lock:
            links = self.conn.execute(
                "SELECT file_id, dest_path FROM move_history WHERE src_path = '__LINK__' ORDER BY id").fetchall()
            photos = self.conn.execute("SELECT id, path FROM files WHERE status != 'trash'").fetchall()
        found = [("link", fid, path) for fid, path in links] + [("moved", fid, path) for fid, path in photos]
        inside = [f for f in found if os.path.normcase(os.path.dirname(os.path.normpath(f[2]))) == home]
        # 同じ近道が、2 回の出力の履歴に載っていることがある
        return list({os.path.normcase(f[2]): f for f in reversed(inside)}.values())

    def has_link_record(self, path: str) -> bool:
        with self.lock:
            return self.conn.execute(
                "SELECT 1 FROM move_history WHERE src_path = '__LINK__' AND dest_path = ?", (path,)).fetchone() is not None

    def update_move_destination(self, old_path: str, new_path: str) -> None:
        """人物フォルダの中身を動かしたとき、出力の履歴（元に戻す）が指す場所も合わせる。"""
        with self.lock:
            self.conn.execute("UPDATE move_history SET dest_path = ? WHERE dest_path = ?", (new_path, old_path))
            self.conn.commit()

    # ------------------------------------------------------------------
    # 「別人」の答え。グループの番号は再グルーピングで変わるので、顔の番号で覚える
    # ------------------------------------------------------------------
    def mark_different_faces(self, face_a: int, face_b: int) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT OR IGNORE INTO people_different (face_a, face_b, created_at) VALUES (?, ?, ?)",
                (min(face_a, face_b), max(face_a, face_b), time.time()))
            self.conn.commit()

    def unmark_different_faces(self, face_a: int, face_b: int) -> None:
        with self.lock:
            self.conn.execute(
                "DELETE FROM people_different WHERE face_a = ? AND face_b = ?",
                (min(face_a, face_b), max(face_a, face_b)))
            self.conn.commit()

    def get_different_faces(self) -> List[Tuple[int, int]]:
        with self.lock:
            return self.conn.execute("SELECT face_a, face_b FROM people_different").fetchall()
