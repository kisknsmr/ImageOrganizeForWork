"""API 窓口: スマート整理（日時イベントまとめ）。"""
from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from ...services import organize_service
from .. import state
from ..schemas import (
    OrganizeApplyRequest,
)

router = APIRouter()


@router.get("/api/organize/capabilities")
def organize_capabilities() -> dict:
    return organize_service.capabilities()


@router.get("/api/organize/preview")
def organize_preview(
    unit: Literal["day", "gap"] = Query("gap"),
    gap_hours: float = Query(6.0, ge=0.1, le=168.0),
    min_group_size: int = Query(1, ge=1, le=10000),
    max_items_per_group: int = Query(8, ge=1, le=100),
) -> dict:
    groups = organize_service.build_time_groups(
        state.db,
        gap_hours=gap_hours,
        min_group_size=min_group_size,
        max_items_per_group=max_items_per_group,
        unit=unit,
    )
    return {"unit": unit, "gap_hours": gap_hours, "min_group_size": min_group_size, "groups": groups}


@router.post("/api/organize/apply")
def organize_apply(payload: OrganizeApplyRequest) -> dict:
    root = os.path.normpath(payload.destination_root)
    parent = os.path.dirname(root) or root
    if not os.path.isdir(root) and not os.path.isdir(parent):
        raise HTTPException(status_code=400, detail="destination_root（または親フォルダ）が存在しません")
    try:
        os.makedirs(root, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"整理先フォルダを作成できません: {exc}") from exc
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="スキャン/解析の実行中は整理を適用できません")
    result = organize_service.apply_groups(
        state.db,
        destination_root=root,
        groups=[group.model_dump() for group in payload.groups],
        status_cb=state.jobs.set_status,
    )
    return {"ok": True, **result}
