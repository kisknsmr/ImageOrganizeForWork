"""DatabaseManager の部品: ファイルの登録と、スキャン結果の反映。"""
import logging
import os
import sqlite3
import time
from typing import Dict, List, Optional, Set, Tuple

from src.config import config
from src.utils import is_in_skipped_folder, path_under_root

from .base import DatabaseBase

logger = logging.getLogger(__name__)

#: 解析結果を消して未解析に戻す。仕分け済み（sorted）の目印は残す
_CLEAR_ANALYSIS = (
    "hash_value = NULL, p_hash = NULL, blur_score = NULL, full_hash = NULL, analyzed_at = NULL, "
    "status = CASE WHEN status = 'sorted' THEN status ELSE 'unprocessed' END"
)


class FileRegistryMixin(DatabaseBase):
    """ファイルの登録と、スキャン結果の反映"""

    def insert_file(self, path: str, size: int, mtime: float) -> bool:
        if not config.validate_path(path):
            logger.warning(f"Invalid path for insert_file: {path}")
            return False
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].lower()
        try:
            with self.lock:
                c = self.conn.cursor()
                c.execute('INSERT OR IGNORE INTO files (path, filename, extension, size, mtime) VALUES (?, ?, ?, ?, ?)',
                          (path, name, ext, size, mtime))
                self.conn.commit()
                return c.rowcount > 0
        except sqlite3.Error as e:
            logger.error(f"Failed to insert file {path}: {e}")
            return False

    def remove_files(self, paths: Set[str]) -> None:
        if not paths:
            return
        valid_paths = [p for p in paths if config.validate_path(p)]
        if len(valid_paths) != len(paths):
            logger.warning(f"Some paths were invalid and skipped: {len(paths) - len(valid_paths)} paths")
        with self.lock:
            try:
                c = self.conn.cursor()
                paths_list = list(valid_paths)
                for i in range(0, len(paths_list), config.BATCH_SIZE_DELETE):
                    chunk = paths_list[i:i + config.BATCH_SIZE_DELETE]
                    placeholders = ','.join('?' for _ in chunk)
                    id_subq = f"SELECT id FROM files WHERE path IN ({placeholders})"
                    c.execute(f"DELETE FROM thumbnails WHERE file_id IN ({id_subq})", chunk)
                    c.execute(f"DELETE FROM file_embeddings WHERE file_id IN ({id_subq})", chunk)
                    c.execute(f"DELETE FROM faces WHERE file_id IN ({id_subq})", chunk)
                    c.execute(f"DELETE FROM face_scans WHERE file_id IN ({id_subq})", chunk)
                    c.execute(f"DELETE FROM file_exif WHERE file_id IN ({id_subq})", chunk)
                    c.execute(f"DELETE FROM files WHERE path IN ({placeholders})", chunk)
                self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Failed to remove files: {e}")
                raise

    def prune_missing_file_paths(self, include_trash: bool = True) -> int:
        """
        DB に登録されたパスについて、ディスク上に実在しない行を削除する（全件チェック）。
        エクスプローラ等でファイルを移動・削除したあとのゴースト行を除去する。

        Args:
            include_trash: True のとき status='trash' の行も対象（実体が消えたゴミ箱行を除去）

        Returns:
            削除した行の件数。

        Note:
            NAS 等が一時的にオフラインのとき、存在しないと誤判定され行が消える可能性がある。
        """
        with self.lock:
            if include_trash:
                rows = self.conn.execute("SELECT id, path FROM files").fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT id, path FROM files WHERE status != 'trash'"
                ).fetchall()

        missing_paths: Set[str] = set()
        invalid_ids: List[int] = []
        # 親ディレクトリの存在チェック結果のキャッシュ（同一フォルダの連続判定を高速化）
        parent_alive: dict = {}
        skipped_offline = 0

        for i, (fid, path) in enumerate(rows):
            if not path or not str(path).strip():
                invalid_ids.append(fid)
                continue
            if not config.validate_path(path):
                invalid_ids.append(fid)
                continue
            norm = os.path.normpath(path)
            try:
                if not os.path.exists(norm):
                    # 親フォルダごと見えない場合は「ファイルが消された」のではなく
                    # OneDrive/NAS/外付けドライブが一時的にオフラインの可能性が高い。
                    # 誤ってライブラリ記録を全消ししないよう、この行は温存する。
                    parent = os.path.dirname(norm)
                    if parent not in parent_alive:
                        try:
                            parent_alive[parent] = os.path.isdir(parent)
                        except OSError:
                            parent_alive[parent] = False
                    if not parent_alive[parent]:
                        skipped_offline += 1
                        continue
                    missing_paths.add(path)
            except OSError as e:
                logger.warning(f"prune_missing_file_paths: exists check failed for {path}: {e}")

            if config.LOW_LOAD_MODE and (i + 1) % 1000 == 0:
                time.sleep(config.LOW_LOAD_SLEEP_TIME)

        removed = 0
        for fid in invalid_ids:
            if self.delete_file_record(fid):
                removed += 1

        if missing_paths:
            self.remove_files(missing_paths)
            removed += len(missing_paths)

        if skipped_offline:
            logger.warning(
                f"prune_missing_file_paths: kept {skipped_offline} row(s) whose parent folder is "
                f"unreachable (offline drive?) instead of deleting them"
            )
        if removed:
            logger.info(f"prune_missing_file_paths: removed {removed} stale row(s)")
        return removed

    def get_file_count(self) -> int:
        with self.lock:
            try:
                return self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            except sqlite3.Error as e:
                logger.error(f"Failed to get file count: {e}")
                return 0

    def get_unprocessed_count(self) -> int:
        """未解析件数（現在の root_path 配下のみ）。"""
        root_path = self.get_setting("root_path")
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT path FROM files WHERE analyzed_at IS NULL AND status != 'trash'").fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get unprocessed count: {e}")
                return 0
        if not root_path:
            return len(rows)
        return sum(1 for (path,) in rows if path_under_root(path, root_path))

    def get_unprocessed_files(self, limit: int = 1000) -> List[Tuple[int, str, str, int]]:
        """未解析ファイル一覧（現在の root_path 配下のみ）。

        SQL の LIMIT ではなく Python 側で絞り込みながら件数を切る。
        LIMIT 後に絞り込むと、範囲外のファイルだけがヒットしたバッチで
        空リストが返り、範囲内の未解析ファイルが取り残されるため。
        """
        root_path = self.get_setting("root_path")
        found: List[Tuple[int, str, str, int]] = []
        with self.lock:
            try:
                for row in self.conn.execute(
                        "SELECT id, path, extension, size FROM files "
                        "WHERE analyzed_at IS NULL AND status != 'trash' ORDER BY id"):
                    if root_path and not path_under_root(row[1], root_path):
                        continue
                    found.append(row)
                    if len(found) >= limit:
                        break
            except sqlite3.Error as e:
                logger.error(f"Failed to get unprocessed files: {e}")
                return []
        return found

    def get_root_scope_stats(self, root_path: str) -> dict:
        """
        指定ルート配下（ゴミ箱を除く）の登録件数・解析状況を集計する。

        scan_scope は、そのうち取り込み（フォルダ走査）の対象になる件数。
        走査しない _AI_・_MY_ フォルダの記録も total には含まれるので、
        「まだ取り込んでいない写真の数」は scan_scope と比べて求める。
        """
        prefix = self.ai_exclusion_prefix()
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT path, analyzed_at FROM files WHERE status != 'trash'").fetchall()
            except sqlite3.Error as e:
                logger.error(f"Failed to get root scope stats for {root_path}: {e}")
                return {"total": 0, "analyzed": 0, "unprocessed": 0, "scan_scope": 0}
        total = 0
        unprocessed = 0
        scan_scope = 0
        for path, analyzed_at in rows:
            if not path_under_root(path, root_path):
                continue
            total += 1
            if analyzed_at is None:
                unprocessed += 1
            if not is_in_skipped_folder(path, prefix):
                scan_scope += 1
        return {"total": total, "analyzed": total - unprocessed, "unprocessed": unprocessed,
                "scan_scope": scan_scope}

    def reset_analysis_under_root(self, root_path: str) -> int:
        """指定ルート配下（ゴミ箱を除く）のファイルを未解析状態に戻す。再解析のテスト/やり直し用。"""
        with self.lock:
            try:
                rows = self.conn.execute(
                    "SELECT id, path FROM files WHERE status != 'trash'").fetchall()
                ids = [fid for fid, path in rows if path_under_root(path, root_path)]
                if not ids:
                    return 0
                self.conn.executemany(f"UPDATE files SET {_CLEAR_ANALYSIS} WHERE id = ?", [(fid,) for fid in ids])
                self.conn.commit()
                return len(ids)
            except sqlite3.Error as e:
                logger.error(f"Failed to reset analysis under root {root_path}: {e}")
                raise

    def refresh_changed_files(self, changed: List[Tuple[str, int, float]]) -> int:
        """
        中身が変わった写真 (path, size, mtime) の記録を更新し、解析をやり直す対象に戻す。

        サムネイルも古い絵のままになるので消す（次に表示するときに作り直される）。
        """
        with self.lock:
            try:
                for path, size, mtime in changed:
                    self.conn.execute(
                        "DELETE FROM thumbnails WHERE file_id IN (SELECT id FROM files WHERE path = ?)", (path,))
                    self.conn.execute(
                        f"UPDATE files SET size = ?, mtime = ?, {_CLEAR_ANALYSIS} WHERE path = ?",
                        (size, mtime, path))
                self.conn.commit()
                return len(changed)
            except sqlite3.Error as e:
                self.conn.rollback()
                logger.error(f"Failed to refresh changed files: {e}")
                raise

    def relink_moved_files(self, moves: List[Tuple[str, str]]) -> int:
        """
        アプリの外で場所が変わった写真 (前のパス, 今のパス) の記録を付け替え、付け替えた件数を返す。

        ID はそのままなので、AI・顔・撮影日時の結果を引き継げる。
        移動履歴の行き先も直す（直さないと、分類確認の画面から元に戻せなくなる）。
        記録が作り直されて、履歴の ID が古いままになっている写真は、ここで今の ID につなぎ直す。
        """
        relinked = 0
        with self.lock:
            try:
                history: Dict[str, List[Tuple[int, int, str]]] = {}
                for hid, file_id, src_path, dest_path in self.conn.execute(
                        "SELECT id, file_id, src_path, dest_path FROM move_history") if moves else ():
                    history.setdefault(dest_path, []).append((hid, file_id, src_path))
                known_ids = {r[0] for r in self.conn.execute("SELECT id FROM files")} if history else set()
                for old_path, new_path in moves:
                    row = self.conn.execute("SELECT id FROM files WHERE path = ?", (old_path,)).fetchone()
                    if row is None:
                        continue
                    cur = self.conn.execute(
                        "UPDATE OR IGNORE files SET path = ?, filename = ? WHERE id = ?",
                        (new_path, os.path.basename(new_path), row[0]))
                    if cur.rowcount == 0:  # 今のパスを別の記録（ゴミ箱など）が使っている
                        continue
                    for hid, file_id, src_path in history.get(old_path, []):
                        is_link = src_path == "__LINK__"  # リンクの履歴の ID は、元の写真を指している
                        if is_link or file_id == row[0] or file_id not in known_ids:
                            self.conn.execute(
                                "UPDATE move_history SET dest_path = ?, file_id = ? WHERE id = ?",
                                (new_path, file_id if is_link else row[0], hid))
                    relinked += 1
                self.conn.commit()
                return relinked
            except sqlite3.Error as e:
                self.conn.rollback()
                logger.error(f"Failed to relink moved files: {e}")
                raise

    def get_scan_snapshot(self) -> List[Tuple[str, int, float, str]]:
        """ゴミ箱以外の全ファイルの (path, size, mtime, status)。ディスクとの差分を調べるために使う。"""
        with self.lock:
            return self.conn.execute(
                "SELECT path, size, mtime, status FROM files WHERE status != 'trash'").fetchall()

    def clear_scan_records(self, root_path: Optional[str] = None) -> dict:
        """
        スキャンで取り込んだファイル記録（とサムネイル）を削除する。

        **ディスク上のファイルには一切触れない。** 消えるのは DB 上の記録だけで、
        次に Scan すれば同じものが再度取り込まれる。

        ゴミ箱(status='trash')の行は対象外にする。これらは既にゴミ箱フォルダへ
        物理移動済みで、記録を消すと元の場所へ戻せなくなるため。
        （ゴミ箱を空にするのは Trash 画面の役割）

        Args:
            root_path: 対象ライブラリ。None ならすべての読み込み記録が対象。

        Returns:
            {"deleted": 削除した件数, "kept_trash": 残したゴミ箱の件数}
        """
        with self.lock:
            try:
                rows = self.conn.execute("SELECT id, path, status FROM files").fetchall()

                target_ids = []
                kept_trash = 0
                for fid, path, status in rows:
                    if status == "trash":
                        kept_trash += 1
                        continue
                    if root_path and not path_under_root(path, root_path):
                        continue
                    target_ids.append(fid)

                # SQLite の変数上限を避けるため分割して関連キャッシュ（AI・顔・EXIF・サムネ）ごと削除する
                for start in range(0, len(target_ids), config.BATCH_SIZE_DELETE):
                    chunk = target_ids[start:start + config.BATCH_SIZE_DELETE]
                    placeholders = ",".join("?" for _ in chunk)
                    self.conn.execute(
                        f"DELETE FROM thumbnails WHERE file_id IN ({placeholders})", chunk)
                    self.conn.execute(
                        f"DELETE FROM file_embeddings WHERE file_id IN ({placeholders})", chunk)
                    self.conn.execute(
                        f"DELETE FROM faces WHERE file_id IN ({placeholders})", chunk)
                    self.conn.execute(
                        f"DELETE FROM face_scans WHERE file_id IN ({placeholders})", chunk)
                    self.conn.execute(
                        f"DELETE FROM file_exif WHERE file_id IN ({placeholders})", chunk)
                    self.conn.execute(
                        f"DELETE FROM files WHERE id IN ({placeholders})", chunk)

                # 顔レコードが 0 件になった人物グループも掃除する
                if target_ids:
                    self.conn.execute(
                        "DELETE FROM people WHERE id NOT IN "
                        "(SELECT DISTINCT person_id FROM faces WHERE person_id IS NOT NULL)"
                    )

                # 現在のライブラリ（または全記録）をクリアしたときは root_path 設定も未設定に戻す
                cur_root_row = self.conn.execute(
                    "SELECT value FROM settings WHERE key = 'root_path'"
                ).fetchone()
                cur_root = cur_root_row[0] if cur_root_row else None
                if root_path is None:
                    self.conn.execute("DELETE FROM settings WHERE key = 'root_path'")
                elif cur_root and os.path.normcase(os.path.normpath(cur_root)) == os.path.normcase(
                    os.path.normpath(root_path)
                ):
                    self.conn.execute("DELETE FROM settings WHERE key = 'root_path'")

                self.conn.commit()
                logger.info(
                    "Cleared %d scan records (root=%s, kept %d trash rows)",
                    len(target_ids), root_path or "ALL", kept_trash,
                )
                return {"deleted": len(target_ids), "kept_trash": kept_trash}
            except sqlite3.Error as e:
                self.conn.rollback()
                logger.error(f"Failed to clear scan records (root={root_path}): {e}")
                raise

    def sync_folder_files_with_relink(
        self,
        folder_path: str,
        include_videos: bool = False,
    ) -> dict:
        """
        指定フォルダ直下の実ファイルを DB と同期する。
        エクスプローラーでフォルダ名を変更・移動した場合でも、ディスク上に無い旧レコードと
        (filename, size) が一致すれば同じ file_id のままパスをリリンクし、AI/顔データを維持する。
        """
        norm_dir = os.path.normpath(folder_path)
        if not os.path.isdir(norm_dir):
            return {"synced": 0, "relinked": 0, "inserted": 0}

        allowed = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
        disk_entries: List[Tuple[str, str, str, int, float]] = []
        try:
            for name in os.listdir(norm_dir):
                full = os.path.normpath(os.path.join(norm_dir, name))
                if not os.path.isfile(full):
                    continue
                ext = os.path.splitext(name)[1].lower()
                if ext not in allowed:
                    continue
                try:
                    st = os.stat(full)
                    disk_entries.append((full, name, ext, int(st.st_size), float(st.st_mtime)))
                except OSError:
                    continue
        except OSError as e:
            logger.error(f"sync_folder_files_with_relink listdir error: {e}")
            return {"synced": 0, "relinked": 0, "inserted": 0}

        relinked = 0
        inserted = 0
        with self.lock:
            try:
                existing_paths = {
                    os.path.normcase(os.path.normpath(r[0])): r[1]
                    for r in self.conn.execute("SELECT path, id FROM files").fetchall()
                }
                for full, name, ext, size, mtime in disk_entries:
                    key = os.path.normcase(full)
                    if key in existing_paths:
                        continue
                    # 同一ファイル名＋サイズで実体が消えている旧レコードがあればパスをリリンク
                    candidates = self.conn.execute(
                        "SELECT id, path, mtime FROM files WHERE filename = ? AND size = ? AND status != 'trash'",
                        (name, size),
                    ).fetchall()
                    matched_id: Optional[int] = None
                    for cid, old_path, old_mtime in candidates:
                        if old_path and not os.path.exists(old_path):
                            if old_mtime is None or abs(float(old_mtime) - mtime) <= 5.0:
                                matched_id = cid
                                break
                    if matched_id is not None:
                        self.conn.execute(
                            "UPDATE files SET path = ? WHERE id = ?",
                            (full, matched_id),
                        )
                        existing_paths[key] = matched_id
                        relinked += 1
                    else:
                        cur = self.conn.execute(
                            "INSERT OR IGNORE INTO files (path, filename, extension, size, mtime, status) "
                            "VALUES (?, ?, ?, ?, ?, 'unprocessed')",
                            (full, name, ext, size, mtime),
                        )
                        if cur.rowcount > 0:
                            inserted += 1
                            existing_paths[key] = cur.lastrowid
                if relinked or inserted:
                    self.conn.commit()
            except sqlite3.Error as e:
                logger.error(f"sync_folder_files_with_relink db error: {e}")
        return {"synced": len(disk_entries), "relinked": relinked, "inserted": inserted}
