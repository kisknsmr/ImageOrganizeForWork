"""DatabaseManager の部品: 人物（名前付け・統合・除外）。"""
import logging
import sqlite3
import time
from typing import Dict, Iterable, List, Set, Tuple

from src.utils import is_in_ai_folder, path_under_root

from .base import DatabaseBase
from .people_merges import KEPT_PERSON

logger = logging.getLogger(__name__)


class PeopleMixin(DatabaseBase):
    """人物（名前付け・統合・除外）"""

    def get_named_people(self) -> List[dict]:
        """再グルーピングで作り直さない人（名前付き・非表示・統合した人・フォルダを作った人）を返す。"""
        with self.lock:
            try:
                rows = self.conn.execute(
                    f"""SELECT id, name, is_named, ignored, representative_face_id
                       FROM people
                       WHERE {KEPT_PERSON}
                       ORDER BY id ASC"""
                ).fetchall()
                return [
                    {
                        "id": r[0],
                        "name": r[1],
                        "is_named": bool(r[2]),
                        "ignored": bool(r[3]),
                        "representative_face_id": r[4],
                    }
                    for r in rows
                ]
            except sqlite3.Error as e:
                logger.error(f"get_named_people error: {e}")
                return []

    def replace_unnamed_people_and_assign(
        self,
        new_clusters: List[Tuple[str, int, List[int]]],
        existing_assignments: List[Tuple[int, int]],
        released_faces: Iterable[int] = (),
    ) -> None:
        """
        未命名の自動人物クラスターを作り直し、顔への person_id 割り当てを一括保存する。
        名前を付けた人・非表示の人・統合した人・フォルダを作った人は保護する。
        new_clusters: [(name, rep_face_id, [face_ids...]), ...]
        existing_assignments: [(person_id, face_id), ...]（自動で付けた顔として覚える）
        released_faces: 前の回に自動で付けた顔。いったん外して、今回の結果だけを残す
        """
        now_ts = time.time()
        with self.lock:
            try:
                # 既存の未命名人物に紐づく顔の person_id をクリアして未命名人物を削除
                self.conn.execute(
                    f"""UPDATE faces SET person_id = NULL
                       WHERE person_id IN (SELECT id FROM people WHERE NOT {KEPT_PERSON})"""
                )
                self.conn.execute(f"DELETE FROM people WHERE NOT {KEPT_PERSON}")
                self.conn.executemany(
                    "UPDATE faces SET person_id = NULL, auto_joined = 0 WHERE id = ?",
                    [(face_id,) for face_id in released_faces],
                )

                if existing_assignments:
                    self.conn.executemany(
                        "UPDATE faces SET person_id = ?, auto_joined = 1 WHERE id = ?",
                        existing_assignments,
                    )

                for name, rep_face_id, face_ids in new_clusters:
                    cur = self.conn.execute(
                        """INSERT INTO people (name, is_named, ignored, representative_face_id, created_at)
                           VALUES (?, 0, 0, ?, ?)""",
                        (name, rep_face_id, now_ts),
                    )
                    pid = cur.lastrowid
                    self.conn.executemany(
                        "UPDATE faces SET person_id = ?, auto_joined = 0 WHERE id = ?",
                        [(pid, fid) for fid in face_ids],
                    )
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"replace_unnamed_people_and_assign error: {e}")
                raise

    def list_people_summary(self, include_ignored: bool = False) -> List[dict]:
        """人物ごとの件数・代表顔ID・サンプルファイルID一覧を返す。"""
        from src.utils import AI_PEOPLE_PREFIX

        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                where = "" if include_ignored else "WHERE p.ignored = 0"
                people_rows = self.conn.execute(
                    f"""SELECT p.id, p.name, p.is_named, p.ignored, p.representative_face_id,
                               {KEPT_PERSON} AS kept,
                               EXISTS (SELECT 1 FROM people_folders WHERE person_id = p.id) AS has_folder
                        FROM people p
                        {where}
                        ORDER BY p.is_named DESC, p.id ASC"""
                ).fetchall()

                face_rows = self.conn.execute(
                    """SELECT fc.person_id, fc.id, fc.file_id, f.path, f.filename, fc.det_score
                       FROM faces fc
                       INNER JOIN files f ON f.id = fc.file_id
                       WHERE fc.person_id IS NOT NULL AND f.status != 'trash'
                       ORDER BY fc.det_score DESC"""
                ).fetchall()

                by_person: Dict[int, List[Tuple[int, int, str, str, float]]] = {}
                # 「移動」で人物フォルダへ入れた写真。出力の対象からは外すが、カードには出す
                in_folder: Dict[int, List[Tuple[int, int, str, str, float]]] = {}
                for pid, face_id, file_id, path, fn, score in face_rows:
                    if root_path and not path_under_root(path, root_path):
                        continue
                    group = in_folder if is_in_ai_folder(path, AI_PEOPLE_PREFIX) else by_person
                    group.setdefault(pid, []).append((face_id, file_id, path, fn, score))

                result = []
                for pid, name, is_named, ignored, rep_face_id, kept, has_folder in people_rows:
                    entries = by_person.get(pid, [])
                    foldered = in_folder.get(pid, [])
                    if not entries and not foldered and not is_named:
                        continue
                    seen_files: Set[int] = set()
                    file_ids: List[int] = []
                    foldered_ids: List[int] = []
                    sample_items: List[dict] = []
                    for idx, (face_id, file_id, path, fn, score) in enumerate([*entries, *foldered]):
                        if file_id in seen_files:
                            continue
                        seen_files.add(file_id)
                        (file_ids if idx < len(entries) else foldered_ids).append(file_id)
                        if len(sample_items) < 10:
                            sample_items.append(
                                {
                                    "id": file_id,
                                    "face_id": face_id,
                                    "filename": fn,
                                    "path": path,
                                    "score": round(float(score), 3),
                                }
                            )
                    faces = [e[0] for e in (*entries, *foldered)]
                    rep = rep_face_id if rep_face_id in faces else (faces[0] if faces else None)
                    result.append(
                        {
                            "id": pid,
                            "name": name,
                            "is_named": bool(is_named),
                            "ignored": bool(ignored),
                            "kept": bool(kept),
                            "has_folder": bool(has_folder),
                            "representative_face_id": rep,
                            "face_count": len(entries),
                            "photo_count": len(file_ids),
                            "file_ids": file_ids,
                            "foldered_file_ids": foldered_ids,
                            "items": sample_items,
                        }
                    )
                result.sort(key=lambda item: (
                    not item["is_named"], -item["photo_count"] - len(item["foldered_file_ids"]), item["id"]))
                return result
            except sqlite3.Error as e:
                logger.error(f"list_people_summary error: {e}")
                return []

    def rename_person(self, person_id: int, new_name: str) -> bool:
        cleaned = new_name.strip()
        if not cleaned:
            return False
        with self.lock:
            try:
                cur = self.conn.execute(
                    "UPDATE people SET name = ?, is_named = 1, ignored = 0 WHERE id = ?",
                    (cleaned, person_id),
                )
                self.conn.commit()
                return cur.rowcount > 0
            except sqlite3.Error as e:
                logger.error(f"rename_person error: {e}")
                return False

    def set_person_ignored(self, person_id: int, ignored: bool) -> bool:
        with self.lock:
            try:
                cur = self.conn.execute(
                    "UPDATE people SET ignored = ? WHERE id = ?",
                    (1 if ignored else 0, person_id),
                )
                self.conn.commit()
                return cur.rowcount > 0
            except sqlite3.Error as e:
                logger.error(f"set_person_ignored error: {e}")
                return False

    def clear_face_data(self) -> dict:
        """顔スキャン結果と人物クラスタをすべてリセットする。"""
        with self.lock:
            try:
                c1 = self.conn.execute("DELETE FROM faces").rowcount
                c2 = self.conn.execute("DELETE FROM face_scans").rowcount
                c3 = self.conn.execute("DELETE FROM people").rowcount
                for table in ("people_merges", "people_folders", "people_different"):
                    self.conn.execute(f"DELETE FROM {table}")
                self.conn.commit()
                return {"faces": c1, "scans": c2, "people": c3}
            except sqlite3.Error as e:
                logger.error(f"clear_face_data error: {e}")
                return {"faces": 0, "scans": 0, "people": 0}
