"""DatabaseManager の部品: 鍵付きフォルダへしまった写真の跡を、記録から消す。"""
import json
import os
from typing import Iterable, List, Optional

from src.config import config

from .base import DatabaseBase

_PENDING = "vault_forgetting"
_TABLES = ("thumbnails", "file_embeddings", "faces", "face_scans", "file_exif", "move_history")
#: Windows のフォルダ名は、大文字と小文字が違っても同じもの
_SAME_CASE = "COLLATE NOCASE" if os.name == "nt" else ""


class VaultMixin(DatabaseBase):
    """鍵付きフォルダへしまった写真の跡を、記録から消す"""

    def start_forgetting(self, paths: Iterable[str]) -> None:
        """これから消すファイルを控える。途中でアプリが終わっても、次に跡を消せるようにするため。"""
        self.set_setting(_PENDING, json.dumps(list(paths)))

    def finish_forgetting(self) -> None:
        """前回、ファイルを消したあとに途中で終わっていたら、残った記録の跡を消す。"""
        pending = self.get_setting(_PENDING)
        if not pending:
            return
        paths = json.loads(pending)
        # フォルダごと見えないときは、消したのではなく、ドライブが外れているだけかもしれない
        gone = [p for p in paths if not os.path.exists(p) and os.path.isdir(os.path.dirname(p))]
        if gone:
            self.forget_files(gone, finished=len(gone) == len(paths))
            self.wipe_forgotten()

    def forget_files(self, paths: Iterable[str], finished: bool = True) -> int:
        """
        写真の記録を、縮小画像・AI の特徴・顔・撮影日時・移動の履歴ごと消す。

        ふつうに消すと、中身が photos.db の空き領域に残る。上書きしながら消す設定にしてから消す。
        """
        paths = list(paths)
        with self.lock:
            self.conn.commit()
            before = self.conn.execute("PRAGMA secure_delete").fetchone()[0]
            self.conn.execute("PRAGMA secure_delete = ON")
            removed = 0
            try:
                for start in range(0, len(paths), config.BATCH_SIZE_DELETE):
                    chunk = paths[start:start + config.BATCH_SIZE_DELETE]
                    marks = ",".join("?" for _ in chunk)
                    ids = [row[0] for row in self.conn.execute(
                        f"SELECT id FROM files WHERE path {_SAME_CASE} IN ({marks})", chunk)]
                    id_marks = ",".join("?" for _ in ids)
                    for table in _TABLES:
                        self.conn.execute(f"DELETE FROM {table} WHERE file_id IN ({id_marks})", ids)
                    # 取り込み直しで番号が変わる前の履歴も、場所で見つけて消す
                    for column in ("src_path", "dest_path"):
                        self.conn.execute(f"DELETE FROM move_history WHERE {column} {_SAME_CASE} IN ({marks})", chunk)
                    removed += self.conn.execute(f"DELETE FROM files WHERE id IN ({id_marks})", ids).rowcount
                if finished:
                    self.conn.execute("DELETE FROM settings WHERE key = ?", (_PENDING,))
                self.conn.commit()
            except BaseException:
                self.conn.rollback()
                raise
            finally:
                self.conn.execute(f"PRAGMA secure_delete = {int(before)}")
            return removed

    def wipe_forgotten(self) -> None:
        """書きかけの記録（photos.db-wal）に残っている、消す前の中身も片付ける。"""
        with self.lock:
            self.conn.commit()
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()

    def get_taken_at(self, fid: int) -> Optional[float]:
        with self.lock:
            row = self.conn.execute("SELECT taken_at FROM file_exif WHERE file_id = ?", (fid,)).fetchone()
        return row[0] if row else None

    def list_people_folders(self) -> List[str]:
        """アプリが作った人物フォルダの場所。"""
        with self.lock:
            return [row[0] for row in self.conn.execute("SELECT DISTINCT folder FROM people_folders")]

    def restore_marks(self, fid: int, status: Optional[str], triage_status: Optional[str]) -> None:
        """鍵付きフォルダから戻した写真に、しまう前の「仕分け済み」と判定を付け直す。"""
        with self.lock:
            self.conn.execute(
                "UPDATE files SET triage_status = ?, status = CASE WHEN ? = 'sorted' THEN 'sorted' ELSE status END "
                "WHERE id = ?", (triage_status, status, fid))
            self.conn.commit()
