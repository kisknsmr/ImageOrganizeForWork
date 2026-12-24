"""AI 分類確認・個別／カテゴリー単位の分類キャンセルサービス。"""
from __future__ import annotations

import logging
import os
from typing import Optional

from src.config import config
from src.database import DatabaseManager
from src.utils import AI_PEOPLE_PREFIX, USER_FOLDER_PREFIX, is_ai_sorted_dirname, strip_folder_mark

logger = logging.getLogger(__name__)


def _norm_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _load_move_history_index(db: DatabaseManager) -> tuple[dict[str, tuple], dict[int, tuple]]:
    """
    move_history を新しい順に読み込み、
      - dest_path (normcase) -> (id, batch_id, file_id, src_path, dest_path, category_name)
      - file_id -> 最新行（補助検索用）
    のインデックスを返す。
    """
    by_dest: dict[str, tuple] = {}
    by_fid: dict[int, tuple] = {}
    with db.lock:
        rows = db.conn.execute(
            """SELECT id, batch_id, file_id, src_path, dest_path, category_name
               FROM move_history
               ORDER BY id DESC"""
        ).fetchall()
    for row in rows:
        mh_id, batch_id, fid, src_path, dest_path, cat_name = row
        if dest_path:
            dk = _norm_key(dest_path)
            if dk not in by_dest:
                by_dest[dk] = row
        if fid is not None and fid not in by_fid:
            by_fid[int(fid)] = row
    return by_dest, by_fid


def _cleanup_empty_dirs(touched_dirs: set[str], root_path: Optional[str]) -> int:
    """空になった AI 分類フォルダを深い階層から安全に削除する（root_path 自体は消さない）。"""
    root_key = _norm_key(root_path) if root_path else ""
    removed = 0
    for d in sorted(touched_dirs, key=len, reverse=True):
        nd = os.path.normpath(d)
        if root_key and _norm_key(nd) == root_key:
            continue
        try:
            if os.path.isdir(nd) and not os.listdir(nd):
                os.rmdir(nd)
                removed += 1
        except OSError:
            pass
    return removed


def list_sorted_folders(db: DatabaseManager, include_videos: bool = False) -> list[dict]:
    """
    現在のライブラリ配下にある AI 分類済みフォルダ一式を返す。
      - kind="category": _AI_<カテゴリー名> および カテゴリー別/<カテゴリー名>
      - kind="mine"    : _MY_<名前>（自分で作ったフォルダ）
      - kind="event"   : _AI_<カテゴリー名> 配下のイベントサブフォルダ
      - kind="people"  : _AI_人物_<名前>
    """
    root = db.get_setting("root_path")
    if not root or not os.path.isdir(root):
        return []

    norm_root = os.path.normpath(root)
    allowed = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS
    trash_folder = db.get_trash_folder()
    trash_key = _norm_key(trash_folder) if trash_folder else ""

    by_dest, _ = _load_move_history_index(db)

    # フォルダごとの move_history 件数（元に戻せる件数 / リンク件数）を事前集計
    undo_by_dir: dict[str, int] = {}
    link_by_dir: dict[str, int] = {}
    for _dk, row in by_dest.items():
        _mh_id, _bid, _fid, src_path, dest_path, _cat = row
        if not dest_path:
            continue
        dir_key = _norm_key(os.path.dirname(dest_path))
        undo_by_dir[dir_key] = undo_by_dir.get(dir_key, 0) + 1
        if src_path == "__LINK__":
            link_by_dir[dir_key] = link_by_dir.get(dir_key, 0) + 1

    results: list[dict] = []
    seen: set[str] = set()

    def _collect_folder(
        folder: str,
        *,
        kind: str,
        display_name: str,
        parent_category: Optional[str] = None,
    ) -> None:
        np = os.path.normpath(folder)
        key = _norm_key(np)
        if key in seen or not os.path.isdir(np):
            return
        if trash_key and (key == trash_key or key.startswith(trash_key + os.sep)):
            return
        seen.add(key)

        file_count = 0
        sub_count = 0
        try:
            for entry in os.scandir(np):
                if entry.is_dir():
                    sub_count += 1
                elif entry.is_file():
                    if os.path.splitext(entry.name)[1].lower() in allowed:
                        file_count += 1
        except OSError:
            return

        if file_count == 0:
            return

        try:
            rel_path = os.path.relpath(np, norm_root)
        except ValueError:
            rel_path = os.path.basename(np)

        undoable = min(file_count, undo_by_dir.get(key, 0))
        link_cnt = min(file_count, link_by_dir.get(key, 0))
        results.append(
            {
                "path": np,
                "name": os.path.basename(np),
                "display_name": display_name,
                "rel_path": rel_path,
                "kind": kind,
                "parent_category": parent_category,
                "file_count": file_count,
                "sub_folder_count": sub_count,
                "undoable_count": undoable,
                "link_count": link_cnt,
            }
        )

    prefix = config.AI_FOLDER_PREFIX

    for dirpath, dirnames, _filenames in os.walk(norm_root):
        dp_key = _norm_key(dirpath)
        if trash_key and (dp_key == trash_key or dp_key.startswith(trash_key + os.sep)):
            dirnames[:] = []
            continue

        base = os.path.basename(dirpath)
        parent_base = os.path.basename(os.path.dirname(dirpath))

        # 1. 人物フォルダ（_AI_人物_*）
        if base.startswith(AI_PEOPLE_PREFIX):
            clean = base[len(AI_PEOPLE_PREFIX) :] or base
            _collect_folder(dirpath, kind="people", display_name=clean)
            dirnames[:] = []
            continue

        # 2. AI カテゴリーフォルダ（_AI_* または カテゴリー別 配下）と、自分で作ったフォルダ（_MY_*）
        is_mine = base.startswith(USER_FOLDER_PREFIX)
        is_ai_cat = (
            is_mine
            or is_ai_sorted_dirname(base, prefix)
            or (parent_base == "カテゴリー別" and dirpath != norm_root)
        )
        if is_ai_cat:
            clean_cat = strip_folder_mark(base)
            _collect_folder(dirpath, kind="mine" if is_mine else "category", display_name=clean_cat)
            # 配下のイベントサブフォルダも列挙する
            for sub_dir, sub_names, _sub_files in os.walk(dirpath):
                if sub_dir == dirpath:
                    sub_names[:] = [d for d in sorted(sub_names) if not d.startswith(".")]
                    continue
                sub_base = os.path.basename(sub_dir)
                _collect_folder(
                    sub_dir,
                    kind="event",
                    display_name=f"{clean_cat} / {sub_base}",
                    parent_category=clean_cat,
                )
                sub_names[:] = [d for d in sorted(sub_names) if not d.startswith(".")]
            dirnames[:] = []
            continue

        dirnames[:] = [d for d in sorted(dirnames) if not d.startswith(".")]

    kind_order = {"category": 0, "mine": 1, "event": 2, "people": 3}
    results.sort(key=lambda r: (kind_order.get(r["kind"], 9), -r["file_count"], r["display_name"]))
    return results


def list_folder_files(
    db: DatabaseManager,
    folder_path: str,
    *,
    page: int = 1,
    limit: int = 80,
    search: str = "",
    include_videos: bool = False,
) -> dict:
    """
    指定フォルダ直下の実ファイルを同期し、各ファイルの移動元（キャンセル先）履歴を添えて返す。
    """
    norm_dir = os.path.normpath(folder_path.strip())
    if not norm_dir or not os.path.isdir(norm_dir):
        raise ValueError("指定されたフォルダが見つかりません")

    sync_info = db.sync_folder_files_with_relink(norm_dir, include_videos=include_videos)
    allowed = config.ALL_EXTENSIONS if include_videos else config.IMAGE_EXTENSIONS

    # ディスク上に実在する直下ファイルだけを基準にする
    disk_keys: set[str] = set()
    try:
        for entry in os.scandir(norm_dir):
            if entry.is_file() and os.path.splitext(entry.name)[1].lower() in allowed:
                disk_keys.add(_norm_key(entry.path))
    except OSError as exc:
        raise ValueError(f"フォルダを読み取れません: {exc}") from exc

    by_dest, by_fid = _load_move_history_index(db)

    with db.lock:
        rows = db.conn.execute(
            """SELECT f.id, f.path, f.filename, f.extension, f.size, f.mtime,
                      f.status, f.triage_status, f.blur_score, e.taken_at
               FROM files f
               LEFT JOIN file_exif e ON e.file_id = f.id
               WHERE f.status != 'trash'"""
        ).fetchall()

        # ハードリンク元の参照用に file_id -> path マップを作っておく
        path_by_id = {int(r[0]): r[1] for r in rows}

    matched: list[dict] = []
    needle = search.strip().lower()
    undoable_total = 0

    for fid, path, filename, ext, size, mtime, status, triage_status, blur_score, taken_at in rows:
        if not path:
            continue
        p_key = _norm_key(path)
        if p_key not in disk_keys:
            continue

        hist = by_dest.get(p_key)
        if hist is None:
            cand = by_fid.get(int(fid))
            if cand is not None and cand[4] and _norm_key(cand[4]) == p_key:
                hist = cand

        is_link = False
        can_undo = False
        original_path: Optional[str] = None
        original_folder: Optional[str] = None
        batch_id: Optional[str] = None
        category_name: Optional[str] = None

        if hist is not None:
            _mh_id, bid, mh_fid, src_path, _dest_path, cat_name = hist
            can_undo = True
            batch_id = bid
            category_name = cat_name
            if src_path == "__LINK__":
                is_link = True
                orig_real = path_by_id.get(int(mh_fid)) if mh_fid is not None else None
                if orig_real:
                    norm_orig = os.path.normpath(orig_real)
                    original_path = norm_orig
                    original_folder = os.path.dirname(norm_orig)
            elif src_path:
                norm_orig = os.path.normpath(src_path)
                original_path = norm_orig
                original_folder = os.path.dirname(norm_orig)

        if can_undo:
            undoable_total += 1

        fname = filename or os.path.basename(path)
        if needle:
            hay = f"{fname} {original_path or ''} {category_name or ''}".lower()
            if needle not in hay:
                continue

        ext_low = (ext or os.path.splitext(fname)[1]).lower()
        content_type = "video" if ext_low in config.VIDEO_EXTENSIONS else "image"

        matched.append(
            {
                "id": int(fid),
                "path": os.path.normpath(path),
                "filename": fname,
                "extension": ext_low,
                "size": int(size or 0),
                "mtime": float(mtime or 0.0),
                "taken_at": float(taken_at) if taken_at is not None else None,
                "status": status,
                "triage_status": triage_status,
                "blur_score": blur_score,
                "content_type": content_type,
                "original_path": original_path,
                "original_folder": original_folder,
                "is_link": is_link,
                "can_undo": can_undo,
                "batch_id": batch_id,
                "category_name": category_name,
            }
        )

    matched.sort(
        key=lambda it: (
            it["taken_at"] if it["taken_at"] is not None else it["mtime"],
            it["filename"].lower(),
        ),
        reverse=True,
    )

    total = len(matched)
    safe_page = max(1, int(page))
    safe_limit = max(1, min(500, int(limit)))
    start = (safe_page - 1) * safe_limit
    page_items = matched[start : start + safe_limit]

    return {
        "folder_path": norm_dir,
        "total": total,
        "page": safe_page,
        "limit": safe_limit,
        "undoable_total": undoable_total,
        "sync_info": sync_info,
        "items": page_items,
    }


def cancel_file_classifications(
    db: DatabaseManager,
    file_ids: list[int],
    *,
    fallback_folder: Optional[str] = None,
    use_root_fallback: bool = True,
) -> dict:
    """
    指定した file_id 群の分類だけを個別にキャンセルして元に戻す。
      - 移動履歴に src_path がある場合: 元のフォルダ（src_path）へ物理移動して復元
      - ハードリンク／コピー（src_path == "__LINK__"）の場合: リンク先のみ安全削除（原本は無傷）
      - 履歴が無い場合: fallback_folder（またはライブラリルート）へ退避移動（use_root_fallback=True 時）
    空になった AI 分類フォルダは自動削除する。
    """
    unique_ids: list[int] = []
    seen_ids: set[int] = set()
    for raw_id in file_ids:
        fid = int(raw_id)
        if fid not in seen_ids:
            seen_ids.add(fid)
            unique_ids.append(fid)

    if not unique_ids:
        return {
            "restored": 0,
            "unlinked": 0,
            "moved_fallback": 0,
            "total_cancelled": 0,
            "failed_ids": [],
            "removed_dirs": 0,
        }

    root_path = db.get_setting("root_path")
    fb_dir: Optional[str] = None
    if fallback_folder and fallback_folder.strip() and os.path.isdir(fallback_folder.strip()):
        fb_dir = os.path.normpath(fallback_folder.strip())
    elif use_root_fallback and root_path and os.path.isdir(root_path):
        fb_dir = os.path.normpath(root_path)

    by_dest, by_fid = _load_move_history_index(db)

    restored = 0
    unlinked = 0
    moved_fallback = 0
    failed_ids: list[int] = []
    touched_dirs: set[str] = set()
    consumed_mh_ids: list[int] = []

    for fid in unique_ids:
        row = db.get_file_by_id(fid)
        if not row or row.get("status") == "trash" or not row.get("path"):
            failed_ids.append(fid)
            continue

        cur_path = os.path.normpath(row["path"])
        cur_key = _norm_key(cur_path)

        hist = by_dest.get(cur_key)
        if hist is None:
            cand = by_fid.get(fid)
            if cand is not None and cand[4] and _norm_key(cand[4]) == cur_key:
                hist = cand

        if hist is not None:
            mh_id, _bid, mh_fid, src_path, dest_path, _cat = hist
            touched_dirs.add(os.path.dirname(cur_path))

            if src_path == "__LINK__":
                try:
                    if os.path.exists(cur_path):
                        os.remove(cur_path)
                    # ハードリンク同期で作られたリンク側 DB 行のみ掃除（原本行 mh_fid は絶対に消さない）
                    if mh_fid is None or int(mh_fid) != fid:
                        db.delete_file_record(fid)
                    consumed_mh_ids.append(int(mh_id))
                    by_dest.pop(cur_key, None)
                    unlinked += 1
                except OSError as exc:
                    logger.error("cancel_file_classifications unlink failed %s: %s", cur_path, exc)
                    failed_ids.append(fid)
            else:
                if db.restore_moved_file(fid, cur_path, src_path):
                    consumed_mh_ids.append(int(mh_id))
                    by_dest.pop(cur_key, None)
                    restored += 1
                else:
                    failed_ids.append(fid)
        elif fb_dir is not None and _norm_key(os.path.dirname(cur_path)) != _norm_key(fb_dir):
            touched_dirs.add(os.path.dirname(cur_path))
            dest = db.move_file_returning_dest(fid, cur_path, fb_dir)
            if dest is not None:
                with db.lock:
                    db.conn.execute(
                        "UPDATE files SET status = CASE WHEN analyzed_at IS NULL THEN 'unprocessed' "
                        "ELSE 'analyzed' END WHERE id = ?", (fid,))
                    db.conn.commit()
                moved_fallback += 1
            else:
                failed_ids.append(fid)
        else:
            failed_ids.append(fid)

    if consumed_mh_ids:
        with db.lock:
            placeholders = ",".join("?" for _ in consumed_mh_ids)
            db.conn.execute(f"DELETE FROM move_history WHERE id IN ({placeholders})", consumed_mh_ids)
            db.conn.commit()

    removed_dirs = _cleanup_empty_dirs(touched_dirs, root_path)

    return {
        "restored": restored,
        "unlinked": unlinked,
        "moved_fallback": moved_fallback,
        "total_cancelled": restored + unlinked + moved_fallback,
        "failed_ids": failed_ids,
        "removed_dirs": removed_dirs,
    }


def cancel_folder_classification(
    db: DatabaseManager,
    folder_path: str,
    *,
    fallback_folder: Optional[str] = None,
    use_root_fallback: bool = True,
    include_videos: bool = True,
) -> dict:
    """
    指定した分類フォルダ直下の写真すべてをキャンセルして元に戻し、空ならフォルダを削除する。
    """
    norm_dir = os.path.normpath(folder_path.strip())
    if not norm_dir or not os.path.isdir(norm_dir):
        raise ValueError("指定されたフォルダが見つかりません")

    root_path = db.get_setting("root_path")
    if root_path and _norm_key(norm_dir) == _norm_key(root_path):
        raise ValueError("ライブラリルート自体はキャンセルできません")

    listing = list_folder_files(
        db,
        norm_dir,
        page=1,
        limit=500_000,
        include_videos=include_videos,
    )
    file_ids = [item["id"] for item in listing["items"]]
    res = cancel_file_classifications(
        db,
        file_ids,
        fallback_folder=fallback_folder,
        use_root_fallback=use_root_fallback,
    )

    # すでに空だった場合も含めフォルダ削除を試行
    if os.path.isdir(norm_dir):
        extra_removed = _cleanup_empty_dirs({norm_dir}, root_path)
        res["removed_dirs"] += extra_removed

    return {"folder_path": norm_dir, **res}
