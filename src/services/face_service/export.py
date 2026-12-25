"""人物（顔）: 人物別フォルダへの出力（ハードリンク・コピー・移動）と元に戻す処理。"""
from __future__ import annotations

import logging
import os
import shutil
import time
import uuid
from typing import Literal, Optional

from src.database import DatabaseManager
from src.services.callbacks import PauseHook, ProgressCallback, StatusCallback, StopPredicate
from src.services.organize_service import sanitize_folder_name
from src.utils import AI_PEOPLE_PREFIX, ensure_ai_folder_name

from .merging import find_link

logger = logging.getLogger(__name__)


ExportMode = Literal["hardlink", "copy", "move"]


def default_people_destination(db: DatabaseManager) -> str:
    root = db.get_setting("root_path")
    if not root:
        return ""
    return os.path.join(os.path.normpath(root), "カテゴリー別")


def _unique_dest_path(folder: str, filename: str) -> str:
    dest = os.path.join(folder, filename)
    if not os.path.exists(dest):
        return dest
    base, ext = os.path.splitext(filename)
    for n in range(1, 1000):
        cand = os.path.join(folder, f"{base}_{n}{ext}")
        if not os.path.exists(cand):
            return cand
    return os.path.join(folder, f"{base}_{int(time.time())}{ext}")


def export_people_folders(
    db: DatabaseManager,
    destination_root: str,
    people_items: list[dict],
    mode: ExportMode = "hardlink",
    *,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """
    チェックされた人物の写真を `<destination_root>/_AI_人物_<名前>/` へ出力する。

    mode:
      - "hardlink"（推奨・既定）: NTFS ハードリンクを作成（追加容量 0 バイト）。
        別ドライブ等で os.link が失敗した場合は自動的にコピーへフォールバック。
      - "copy": 実ファイルをコピー。
      - "move": 実ファイルを移動（move_history 記録）。
    """
    root = os.path.normpath(destination_root.strip())
    if not root:
        raise ValueError("destination_root is empty")

    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    valid_items = [p for p in people_items if p.get("file_ids")]
    total_people = len(valid_items)
    total_files = sum(len(p.get("file_ids", [])) for p in valid_items)

    batch_id = uuid.uuid4().hex[:12]
    hardlinked = 0
    copied = 0
    moved = 0
    skipped = 0
    failed_ids: list[int] = []
    folders_out: list[dict] = []
    history_rows: list[tuple[int, str, str, str]] = []
    processed = 0
    stopped = False
    last_emit_ts = 0.0

    emit(f"人物フォルダ出力を開始: {total_people} 人（延べ {total_files:,} 件）")
    prog(0, total_files)

    for p_idx, item in enumerate(valid_items, start=1):
        pause_wait()
        if stop():
            stopped = True
            break

        raw_name = str(item.get("name", "")).strip()
        folder_name = ensure_ai_folder_name(sanitize_folder_name(raw_name), AI_PEOPLE_PREFIX)
        file_ids = [int(fid) for fid in item.get("file_ids", [])]
        if not file_ids:
            continue

        dest_dir = os.path.join(root, folder_name)
        emit(f"出力中: {folder_name}（{p_idx}/{total_people} 人 · {processed:,} / {total_files:,} 件）")
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except OSError as exc:
            logger.error("export_people_folders mkdir failed %s: %s", dest_dir, exc)
            failed_ids.extend(file_ids)
            processed += len(file_ids)
            prog(processed, total_files)
            folders_out.append({"name": folder_name, "path": dest_dir, "count": 0, "error": str(exc)})
            continue

        folder_ok = 0
        skipped_before = skipped
        for idx_in_person, fid in enumerate(file_ids, start=1):
            pause_wait()
            if stop():
                stopped = True
                break

            row = db.get_file_by_id(fid)
            if not row or row.get("status") == "trash":
                failed_ids.append(fid)
                processed += 1
                continue
            src = row["path"]
            if not src or not os.path.exists(src):
                failed_ids.append(fid)
                processed += 1
                continue

            filename = row.get("filename") or os.path.basename(src)

            if mode == "move":
                dest_path = db.move_file_returning_dest(fid, src, dest_dir)
                if dest_path is None:
                    failed_ids.append(fid)
                else:
                    moved += 1
                    folder_ok += 1
                    if os.path.abspath(src) != os.path.abspath(dest_path):
                        history_rows.append((fid, src, dest_path, folder_name))
            else:
                # hardlink / copy: 既に同名で同一ファイル（同じ inode / サイズ）が配置済みならスキップ
                candidate = os.path.join(dest_dir, os.path.basename(src))
                already_linked = False
                if os.path.exists(candidate):
                    try:
                        already_linked = find_link(src, dest_dir) is not None
                        skipped += already_linked
                    except OSError:
                        pass
                    if not already_linked:
                        candidate = _unique_dest_path(dest_dir, os.path.basename(src))

                if not already_linked:
                    if mode == "hardlink":
                        try:
                            os.link(src, candidate)
                            hardlinked += 1
                            folder_ok += 1
                            history_rows.append((fid, "__LINK__", candidate, folder_name))
                        except OSError:
                            try:
                                shutil.copy2(src, candidate)
                                copied += 1
                                folder_ok += 1
                                history_rows.append((fid, "__LINK__", candidate, folder_name))
                            except OSError as exc:
                                logger.error("export_people_folders fallback copy failed %s: %s", src, exc)
                                failed_ids.append(fid)
                    else:
                        try:
                            shutil.copy2(src, candidate)
                            copied += 1
                            folder_ok += 1
                            history_rows.append((fid, "__LINK__", candidate, folder_name))
                        except OSError as exc:
                            logger.error("export_people_folders copy failed %s: %s", src, exc)
                            failed_ids.append(fid)

            processed += 1
            prog(processed, total_files)
            now = time.monotonic()
            if idx_in_person == 1 or idx_in_person == len(file_ids) or (now - last_emit_ts) >= 0.08:
                last_emit_ts = now
                emit(
                    f"出力中: {folder_name}（{p_idx}/{total_people}）· {filename}"
                    f"（{processed:,} / {total_files:,} 件）"
                )

        if item.get("id") is not None and (folder_ok or skipped > skipped_before):
            # この人のフォルダを覚える。統合したときに中身をまとめるため
            db.add_person_folder(int(item["id"]), dest_dir)
        folders_out.append({"name": folder_name, "path": dest_dir, "count": folder_ok})
        if stopped:
            break

    if history_rows:
        db.record_move_history(batch_id, history_rows)

    prog(processed, total_files)
    parts: list[str] = []
    if hardlinked:
        parts.append(f"ハードリンク {hardlinked:,} 件")
    if copied:
        parts.append(f"コピー {copied:,} 件")
    if moved:
        parts.append(f"移動 {moved:,} 件")
    if skipped:
        parts.append(f"既存スキップ {skipped:,} 件")
    detail = " / ".join(parts) if parts else "0 件"
    if stopped:
        emit(f"人物フォルダ出力を中止しました（途中まで: {detail} · Undo可）")
    else:
        emit(f"完了: {len(folders_out)} フォルダへ出力しました（{detail}）")

    return {
        "batch_id": batch_id if history_rows else None,
        "mode": mode,
        "hardlinked": hardlinked,
        "copied": copied,
        "moved": moved,
        "skipped": skipped,
        "failed_ids": failed_ids,
        "folders": folders_out,
        "stopped": stopped,
    }


def undo_people_export_batch(
    db: DatabaseManager,
    batch_id: str,
    *,
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
) -> dict:
    """
    人物出力バッチを取り消す。
    - ハードリンク/コピーで作成したファイル（src_path == "__LINK__"）は出力先のみ安全に削除（原本は一切触らない）。
    - move で移動したファイルは元のパスへ復元。
    """
    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)

    items = db.get_move_batch_items(batch_id)
    if not items:
        emit("取り消す対象が見つかりませんでした")
        return {"batch_id": batch_id, "restored": 0, "removed_links": 0, "failed_ids": [], "removed_dirs": 0}

    total = len(items)
    restored = 0
    removed_links = 0
    undone_ids: list[int] = []
    failed: list[int] = []
    touched_dirs: set[str] = set()
    last_emit_ts = 0.0

    emit(f"人物フォルダ出力を取り消しています...（0 / {total:,} 件）")
    prog(0, total)

    for idx, (fid, src_path, dest_path, _cat) in enumerate(items, start=1):
        touched_dirs.add(os.path.dirname(dest_path))
        if src_path == "__LINK__":
            try:
                if os.path.exists(dest_path):
                    os.remove(dest_path)
                removed_links += 1
                undone_ids.append(fid)
            except OSError:
                failed.append(fid)
        else:
            if db.restore_moved_file(fid, dest_path, src_path):
                restored += 1
                undone_ids.append(fid)
            else:
                failed.append(fid)
        prog(idx, total)
        now = time.monotonic()
        if idx == 1 or idx == total or (now - last_emit_ts) >= 0.08:
            last_emit_ts = now
            emit(f"人物フォルダ出力を取り消しています...（{idx:,} / {total:,} 件）")

    db.forget_undone_moves(batch_id, [fid for fid in undone_ids if fid not in failed])

    removed_dirs = 0
    for d in sorted(touched_dirs, key=len, reverse=True):
        try:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
                removed_dirs += 1
        except OSError:
            pass
    db.forget_person_folders([d for d in touched_dirs if not os.path.isdir(d)])

    prog(total, total)
    if removed_links > 0:
        emit(f"完了: 作成したリンク/コピー {removed_links:,} 件を取り消しました（原本は無傷です）")
    else:
        emit(f"完了: {restored:,} 件を元の場所へ戻しました")

    return {
        "batch_id": batch_id,
        "restored": restored,
        "removed_links": removed_links,
        "failed_ids": failed,
        "removed_dirs": removed_dirs,
    }
