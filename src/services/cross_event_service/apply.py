"""クロス分類: イベントごとのフォルダへのまとめ（移動・ハードリンク・コピー）。"""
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

logger = logging.getLogger(__name__)


CompanionMode = Literal["hardlink", "move", "copy"]


def _unique_dest_path(folder: str, filename: str) -> str:
    base, ext = os.path.splitext(filename)
    for n in range(1, 1000):
        cand = os.path.join(folder, f"{base}_{n}{ext}")
        if not os.path.exists(cand):
            return cand
    return os.path.join(folder, f"{base}_{int(time.time())}{ext}")


def apply_cross_events(
    db: DatabaseManager,
    target_folder: str,
    events: list[dict],
    *,
    companion_mode: CompanionMode = "hardlink",
    status_cb: Optional[StatusCallback] = None,
    progress_cb: Optional[ProgressCallback] = None,
    should_stop: Optional[StopPredicate] = None,
    wait_if_paused: Optional[PauseHook] = None,
) -> dict:
    """
    選択されたイベントごとに `<target_folder>/<イベント名>/` を作成し、
      - 本体写真（anchor_file_ids）を移動
      - 引き寄せ写真（companion_file_ids）を指定モード（hardlink / move / copy）で合流
    すべて move_history に記録するためワンクリック Undo で安全に元へ戻せる。
    """
    root = os.path.normpath(target_folder.strip())
    if not root or not os.path.isdir(root):
        raise ValueError("対象フォルダが存在しません")

    emit = status_cb or (lambda _m: None)
    prog = progress_cb or (lambda _c, _t: None)
    stop = should_stop or (lambda: False)
    pause_wait = wait_if_paused or (lambda: None)

    valid_events = [
        ev for ev in events if ev.get("anchor_file_ids") or ev.get("companion_file_ids")
    ]
    total_events = len(valid_events)
    total_ops = sum(
        len(ev.get("anchor_file_ids", [])) + len(ev.get("companion_file_ids", []))
        for ev in valid_events
    )

    batch_id = uuid.uuid4().hex[:12]
    moved_anchors = 0
    companion_linked = 0
    companion_copied = 0
    companion_moved = 0
    skipped = 0
    failed_ids: list[int] = []
    folders_out: list[dict] = []
    history_rows: list[tuple[int, str, str, str]] = []
    processed = 0
    stopped = False
    last_emit_ts = 0.0

    emit(f"イベントまとめを開始: {total_events} イベント（計 {total_ops:,} 件）")
    prog(0, total_ops)

    for ev_idx, ev in enumerate(valid_events, start=1):
        pause_wait()
        if stop():
            stopped = True
            break

        folder_name = sanitize_folder_name(str(ev.get("name", "")).strip() or "イベント")
        dest_dir = os.path.join(root, folder_name)
        anchor_ids = [int(fid) for fid in ev.get("anchor_file_ids", [])]
        companion_ids = [int(fid) for fid in ev.get("companion_file_ids", [])]

        emit(f"まとめ中: {folder_name}（{ev_idx}/{total_events} · {processed:,} / {total_ops:,} 件）")
        try:
            os.makedirs(dest_dir, exist_ok=True)
        except OSError as exc:
            logger.error("apply_cross_events mkdir failed %s: %s", dest_dir, exc)
            failed_ids.extend(anchor_ids)
            failed_ids.extend(companion_ids)
            processed += len(anchor_ids) + len(companion_ids)
            prog(processed, total_ops)
            folders_out.append({"name": folder_name, "path": dest_dir, "count": 0, "error": str(exc)})
            continue

        ev_ok = 0
        # 1. 本体（アンカー）を移動
        for fid in anchor_ids:
            pause_wait()
            if stop():
                stopped = True
                break
            row = db.get_file_by_id(fid)
            if not row or row.get("status") == "trash":
                failed_ids.append(fid)
                processed += 1
                prog(processed, total_ops)
                continue
            src = row["path"]
            filename = row.get("filename") or os.path.basename(src)
            dest_path = db.move_file_returning_dest(fid, src, dest_dir)
            if dest_path is None:
                failed_ids.append(fid)
            else:
                moved_anchors += 1
                ev_ok += 1
                if os.path.abspath(src) != os.path.abspath(dest_path):
                    history_rows.append((fid, src, dest_path, folder_name))
            processed += 1
            prog(processed, total_ops)
            now = time.monotonic()
            if (now - last_emit_ts) >= 0.08 or processed == total_ops:
                last_emit_ts = now
                emit(f"まとめ中: {folder_name} · {filename}（{processed:,} / {total_ops:,} 件）")

        # 2. 引き寄せ（コンパニオン）をモードに応じて合流
        if not stopped:
            for fid in companion_ids:
                pause_wait()
                if stop():
                    stopped = True
                    break
                row = db.get_file_by_id(fid)
                if not row or row.get("status") == "trash":
                    failed_ids.append(fid)
                    processed += 1
                    prog(processed, total_ops)
                    continue
                src = row["path"]
                if not src or not os.path.exists(src):
                    failed_ids.append(fid)
                    processed += 1
                    prog(processed, total_ops)
                    continue
                filename = row.get("filename") or os.path.basename(src)

                if companion_mode == "move":
                    dest_path = db.move_file_returning_dest(fid, src, dest_dir)
                    if dest_path is None:
                        failed_ids.append(fid)
                    else:
                        companion_moved += 1
                        ev_ok += 1
                        if os.path.abspath(src) != os.path.abspath(dest_path):
                            history_rows.append((fid, src, dest_path, folder_name))
                else:
                    candidate = os.path.join(dest_dir, os.path.basename(src))
                    already = False
                    if os.path.exists(candidate):
                        try:
                            if os.path.samefile(src, candidate):
                                skipped += 1
                                already = True
                        except OSError:
                            pass
                        if not already:
                            candidate = _unique_dest_path(dest_dir, os.path.basename(src))
                    if not already:
                        if companion_mode == "hardlink":
                            try:
                                os.link(src, candidate)
                                companion_linked += 1
                                ev_ok += 1
                                history_rows.append((fid, "__LINK__", candidate, folder_name))
                            except OSError:
                                try:
                                    shutil.copy2(src, candidate)
                                    companion_copied += 1
                                    ev_ok += 1
                                    history_rows.append((fid, "__LINK__", candidate, folder_name))
                                except OSError:
                                    failed_ids.append(fid)
                        else:
                            try:
                                shutil.copy2(src, candidate)
                                companion_copied += 1
                                ev_ok += 1
                                history_rows.append((fid, "__LINK__", candidate, folder_name))
                            except OSError:
                                failed_ids.append(fid)

                processed += 1
                prog(processed, total_ops)
                now = time.monotonic()
                if (now - last_emit_ts) >= 0.08 or processed == total_ops:
                    last_emit_ts = now
                    emit(f"引き寄せ中: {folder_name} · {filename}（{processed:,} / {total_ops:,} 件）")

        folders_out.append({"name": folder_name, "path": dest_dir, "count": ev_ok})
        if stopped:
            break

    if history_rows:
        db.record_move_history(batch_id, history_rows)

    prog(processed, total_ops)
    parts: list[str] = []
    if moved_anchors:
        parts.append(f"本体移動 {moved_anchors:,} 件")
    if companion_linked:
        parts.append(f"引き寄せリンク {companion_linked:,} 件")
    if companion_moved:
        parts.append(f"引き寄せ移動 {companion_moved:,} 件")
    if companion_copied:
        parts.append(f"引き寄せコピー {companion_copied:,} 件")
    detail = " / ".join(parts) if parts else "0 件"
    if stopped:
        emit(f"イベントまとめを中止しました（途中まで: {detail} · Undo可）")
    else:
        emit(f"完了: {len(folders_out)} イベントフォルダを作成しました（{detail} · Undo可）")

    return {
        "batch_id": batch_id if history_rows else None,
        "moved_anchors": moved_anchors,
        "companion_linked": companion_linked,
        "companion_moved": companion_moved,
        "companion_copied": companion_copied,
        "skipped": skipped,
        "failed_ids": failed_ids,
        "folders": folders_out,
        "stopped": stopped,
    }
