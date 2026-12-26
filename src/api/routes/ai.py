"""API 窓口: AI 自動カテゴリー発見・分類（ONNX CLIP）。"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Query

from ...config import config
from ...services import ai_category_service, ai_review_service
from .. import state
from ..schemas import (
    AiCategoryApplyRequest,
    AiRegroupRequest,
    AiReviewCancelFilesRequest,
    AiReviewCancelFolderRequest,
    CustomConceptRequest,
    NamedPlaceRequest,
)

router = APIRouter()


def _run_ai_embed(include_videos: bool = False) -> None:
    result = ai_category_service.run_embedding_job(
        state.db,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
        include_videos=include_videos,
    )
    state.jobs.set_result(result)


def _run_ai_move(destination_root: str, categories: list[dict]) -> None:
    result = ai_category_service.apply_category_plan(
        state.db,
        destination_root=destination_root,
        categories=categories,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
        should_stop=state.jobs.should_stop,
        wait_if_paused=state.jobs.wait_if_paused,
    )
    state.jobs.set_result(result)


def _run_ai_undo(batch_id: str) -> None:
    result = ai_category_service.undo_move_batch(
        state.db,
        batch_id,
        status_cb=state.jobs.set_status,
        progress_cb=state.jobs.set_progress,
    )
    state.jobs.set_result(result)


# ----------------------------------------------------------------------
# Phase 1: AI 自動カテゴリー発見・分類（ONNX CLIP）
# ----------------------------------------------------------------------
@router.get("/api/ai/capabilities")
def ai_capabilities(include_videos: bool = False) -> dict:
    caps = ai_category_service.runtime_capabilities()
    stats = state.db.get_embedding_stats(ai_category_service.MODEL_ID, include_videos=include_videos)
    batches = state.db.get_recent_move_batches(limit=10)
    return {
        **caps,
        "embedding_stats": stats,
        "recent_batches": batches,
    }


@router.post("/api/ai/embed/start")
def ai_embed_start(include_videos: bool = False) -> dict:
    caps = ai_category_service.runtime_capabilities()
    if not caps["available"]:
        raise HTTPException(
            status_code=503,
            detail=f"ONNX CLIP ランタイムが利用できません: {caps.get('error', '未導入')}",
        )
    stats = state.db.get_embedding_stats(ai_category_service.MODEL_ID, include_videos=include_videos)
    if stats["total"] == 0:
        return {
            "started": False,
            "message": "登録されたファイルがありません。先にフォルダをスキャンしてください。",
            "job": state.jobs.snapshot(),
        }
    if stats["pending"] == 0:
        return {
            "started": False,
            "message": f"全 {stats['embedded']:,} 件の AI 特徴解析が完了済みです。",
            "job": state.jobs.snapshot(),
        }
    state.start_job("ai_embed", _run_ai_embed, include_videos)
    return {"started": True, "pending": stats["pending"], "job": state.jobs.snapshot()}


@router.post("/api/ai/embed/reset")
def ai_embed_reset() -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中はリセットできません")
    cleared = state.db.clear_embeddings()
    return {"ok": True, "cleared": cleared}


@router.get("/api/ai/categories/discover")
def ai_categories_discover(
    min_score: float = Query(0.22, ge=0.10, le=0.50),
    min_category_count: int = Query(5, ge=1, le=500),
    include_unknown_clusters: bool = True,
    only_unsorted: bool = False,
    include_videos: bool = False,
    max_preview_items: int = Query(12, ge=1, le=50),
    photos_per_group: int = Query(30, ge=2, le=500),
    learn_folders: bool = True,
    use_context: bool = True,
    min_confidence: float = Query(0.8, ge=0.5, le=0.99),
) -> dict:
    caps = ai_category_service.runtime_capabilities()
    if not caps["available"]:
        raise HTTPException(
            status_code=503,
            detail=f"ONNX CLIP ランタイムが利用できません: {caps.get('error', '未導入')}",
        )
    return ai_category_service.discover_categories(
        state.db,
        min_score=min_score,
        min_category_count=min_category_count,
        include_unknown_clusters=include_unknown_clusters,
        only_unsorted=only_unsorted,
        max_preview_items=max_preview_items,
        include_videos=include_videos,
        photos_per_group=photos_per_group,
        learn_folders=learn_folders,
        use_context=use_context,
        min_confidence=min_confidence,
    )


@router.get("/api/ai/places")
def ai_places(include_videos: bool = False) -> dict:
    """名前を付けた場所と、よく行く場所の一覧。"""
    return ai_category_service.list_places(state.db, include_videos=include_videos)


@router.post("/api/ai/places")
def ai_places_save(payload: NamedPlaceRequest) -> dict:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="場所の名前を入れてください")
    place_id = state.db.save_named_place(name, payload.lat, payload.lon, payload.id)
    return {"ok": True, "id": place_id, "name": name}


@router.delete("/api/ai/places/{place_id}")
def ai_places_delete(place_id: int) -> dict:
    return {"ok": True, "removed": state.db.delete_named_place(place_id)}


@router.post("/api/ai/categories/regroup")
def ai_categories_regroup(payload: AiRegroupRequest) -> dict:
    """渡された写真だけをまとめ直した候補を返す（写真も記録も変えない）。"""
    return ai_category_service.regroup_photos(
        state.db,
        payload.file_ids,
        photos_per_group=payload.photos_per_group,
        min_similarity=payload.min_similarity,
        min_count=payload.min_count,
    )


@router.get("/api/ai/concepts")
def ai_concepts_list() -> dict:
    builtin = [{"name": s.name, "source": "builtin"} for s in ai_category_service.DEFAULT_CONCEPT_CATALOG]
    custom = state.db.get_custom_categories_with_prompts()
    return {"builtin": builtin, "custom": custom}


@router.post("/api/ai/concepts")
def ai_concepts_add(payload: CustomConceptRequest) -> dict:
    name = payload.name.strip()
    prefix = config.AI_FOLDER_PREFIX
    if prefix and name.startswith(prefix):
        name = name[len(prefix):].strip()
    if not name:
        raise HTTPException(status_code=400, detail="カテゴリー名を入力してください")
    ok = state.db.upsert_custom_category(name, payload.prompt)
    if not ok:
        raise HTTPException(status_code=500, detail="カテゴリーの保存に失敗しました")
    return {"ok": True, "name": name, "prompt": payload.prompt}


@router.delete("/api/ai/concepts/{name}")
def ai_concepts_delete(name: str) -> dict:
    removed = state.db.remove_custom_category(name)
    return {"ok": True, "removed": removed}


def _check_folders(payload: AiCategoryApplyRequest) -> None:
    """もうあるフォルダへ入れる分は、動かし始める前に、使ってよい場所か確かめる。"""
    for category in payload.categories:
        if category.folder:
            try:
                ai_category_service.existing_folder(state.db, category.folder)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/ai/categories/apply")
def ai_categories_apply(payload: AiCategoryApplyRequest) -> dict:
    root = os.path.normpath(payload.destination_root)
    parent = os.path.dirname(root) or root
    if not os.path.isdir(root) and not os.path.isdir(parent):
        raise HTTPException(status_code=400, detail="出力先フォルダ（または親フォルダ）が存在しません")
    _check_folders(payload)
    try:
        os.makedirs(root, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"出力先フォルダを作成できません: {exc}") from exc
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は移動を実行できません")
    result = ai_category_service.apply_category_plan(
        state.db,
        destination_root=root,
        categories=[c.model_dump() for c in payload.categories],
    )
    return {"ok": True, **result}


@router.post("/api/ai/categories/apply/start")
def ai_categories_apply_start(payload: AiCategoryApplyRequest) -> dict:
    root = os.path.normpath(payload.destination_root)
    parent = os.path.dirname(root) or root
    if not os.path.isdir(root) and not os.path.isdir(parent):
        raise HTTPException(status_code=400, detail="出力先フォルダ（または親フォルダ）が存在しません")
    _check_folders(payload)
    try:
        os.makedirs(root, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"出力先フォルダを作成できません: {exc}") from exc
    cats = [c.model_dump() for c in payload.categories]
    total_files = sum(len(c.get("file_ids", [])) for c in cats)
    state.start_job("ai_move", _run_ai_move, root, cats)
    return {"started": True, "total": total_files, "job": state.jobs.snapshot()}


@router.get("/api/ai/moves/history")
def ai_moves_history() -> dict:
    return {"batches": state.db.get_recent_move_batches(limit=10)}


@router.post("/api/ai/moves/{batch_id}/undo")
def ai_moves_undo(batch_id: str) -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は元に戻せません")
    result = ai_category_service.undo_move_batch(state.db, batch_id)
    return {"ok": True, **result}


@router.post("/api/ai/moves/{batch_id}/undo/start")
def ai_moves_undo_start(batch_id: str) -> dict:
    state.start_job("ai_undo", _run_ai_undo, batch_id)
    return {"started": True, "job": state.jobs.snapshot()}


# ----------------------------------------------------------------------
# 分類確認ビュー（カテゴリー別の中身確認・個別キャンセル・単一カテゴリー戻し）
# ----------------------------------------------------------------------
@router.get("/api/ai/review/folders")
def ai_review_folders(include_videos: bool = False) -> dict:
    folders = ai_review_service.list_sorted_folders(state.db, include_videos=include_videos)
    return {
        "folders": folders,
        "root_path": state.db.get_setting("root_path"),
    }


@router.get("/api/ai/review/files")
def ai_review_files(
    folder_path: str = Query(..., min_length=1),
    page: int = Query(1, ge=1),
    limit: int = Query(80, ge=1, le=500),
    search: str = Query(""),
    include_videos: bool = False,
) -> dict:
    try:
        return ai_review_service.list_folder_files(
            state.db,
            folder_path,
            page=page,
            limit=limit,
            search=search,
            include_videos=include_videos,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/ai/review/cancel-files")
def ai_review_cancel_files(payload: AiReviewCancelFilesRequest) -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は分類キャンセルできません")
    result = ai_review_service.cancel_file_classifications(
        state.db,
        payload.file_ids,
        fallback_folder=payload.fallback_folder,
        use_root_fallback=payload.use_root_fallback,
    )
    return {"ok": True, **result}


@router.post("/api/ai/review/cancel-folder")
def ai_review_cancel_folder(payload: AiReviewCancelFolderRequest) -> dict:
    if state.jobs.snapshot()["running"]:
        raise HTTPException(status_code=409, detail="ジョブ実行中は分類キャンセルできません")
    try:
        result = ai_review_service.cancel_folder_classification(
            state.db,
            payload.folder_path,
            fallback_folder=payload.fallback_folder,
            use_root_fallback=payload.use_root_fallback,
            include_videos=payload.include_videos,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, **result}
