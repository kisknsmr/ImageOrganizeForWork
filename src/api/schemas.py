"""画面から届くデータの形（リクエストの Pydantic モデル）。"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

TRIAGE_ACTIONS = {"keep", "discard", "skip"}


class ScanStartRequest(BaseModel):
    root_path: str = Field(..., min_length=1)
    include_videos: bool = False
    #: アプリを開いたときの自動の取り込み（見つからない写真の記録を消さない）
    auto: bool = False


class OpenFolderRequest(BaseModel):
    path: str = Field(..., min_length=1)


class PreprocessStartRequest(BaseModel):
    """振り分けの開始。mode=full はカテゴリフォルダの中も見直す。"""
    root_path: str = Field(..., min_length=1)
    mode: Literal["incremental", "full"] = "incremental"


class EmptyDirsRemoveRequest(BaseModel):
    """空フォルダの削除。連なった空フォルダは階層数に関係なくまとめて消える。"""
    root_path: str = Field(..., min_length=1)


class LibraryClearRequest(BaseModel):
    """読み込み記録の消去。current = 現在のライブラリのみ / all = 全記録。"""
    scope: Literal["current", "all"] = "current"
    root_path: Optional[str] = None


class TriageRequest(BaseModel):
    action: Optional[Literal["keep", "discard", "skip"]] = None


class BatchTriageItem(BaseModel):
    id: int
    action: Optional[Literal["keep", "discard", "skip"]] = None


class BatchTriageRequest(BaseModel):
    items: list[BatchTriageItem]


class FileIdsRequest(BaseModel):
    file_ids: list[int]


class MoveFileRequest(BaseModel):
    destination_folder: str = Field(..., min_length=1)


class BatchMoveRequest(BaseModel):
    file_ids: list[int]
    destination_folder: str = Field(..., min_length=1)


class CreateFolderRequest(BaseModel):
    path: str = Field(..., min_length=1)


class SettingsUpdateRequest(BaseModel):
    """設定の保存。送られてきた項目だけを変える。"""
    trash_folder: Optional[str] = None
    #: 開発者モード: _AI_ フォルダも取り込みと AI 自動分類の対象にする
    include_ai_folders: Optional[bool] = None


class OrganizeApplyGroup(BaseModel):
    name: str = Field(..., min_length=1)
    file_ids: list[int] = Field(..., min_length=1)


class OrganizeApplyRequest(BaseModel):
    destination_root: str = Field(..., min_length=1)
    groups: list[OrganizeApplyGroup] = Field(..., min_length=1)


class BulkSimilarRequest(BaseModel):
    folder: str = Field(..., min_length=1)
    #: 見本にする写真
    sample_ids: list[int] = Field(default_factory=list)
    #: 行き先のフォルダ。もう入っている写真も見本にする
    destination: Optional[str] = None


class BulkMoveRequest(BaseModel):
    file_ids: list[int] = Field(..., min_length=1)
    #: 今あるフォルダへ移すとき、その場所
    destination: Optional[str] = None
    #: 新しいフォルダへ移すとき、その名前
    new_folder: Optional[str] = None
    #: 新しいフォルダに「自分で作った」印を付け、次の自動分類の対象から外す
    exclude_from_ai: bool = True


class CustomConceptRequest(BaseModel):
    name: str = Field(..., min_length=1)
    prompt: Optional[str] = None


class AiCategoryApplyItem(BaseModel):
    name: str = Field(..., min_length=1)
    file_ids: list[int] = Field(..., min_length=1)
    #: もうあるフォルダへ入れるとき、その場所。省くと、名前のフォルダを新しく作る
    folder: Optional[str] = None


class AiCategoryApplyRequest(BaseModel):
    destination_root: str = Field(..., min_length=1)
    categories: list[AiCategoryApplyItem] = Field(..., min_length=1)


class NamedPlaceRequest(BaseModel):
    name: str
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    #: もう名前がある場所を付け直すとき、その番号
    id: Optional[int] = None


class AiRegroupRequest(BaseModel):
    file_ids: list[int] = Field(..., min_length=1)
    photos_per_group: int = Field(30, ge=2, le=500)
    min_similarity: float = Field(0.8, ge=0.5, le=0.99)
    min_count: int = Field(5, ge=2, le=500)


class FaceClusterRequest(BaseModel):
    #: 省くと、使っている AI に合うおすすめの値
    similarity_threshold: Optional[float] = Field(None, ge=0.25, le=0.75)
    min_faces: int = Field(2, ge=1, le=50)
    merge_similar: bool = False


class PeopleHighQualityRequest(BaseModel):
    enabled: bool


class PersonRenameRequest(BaseModel):
    name: str = Field(..., min_length=1)


class PersonIgnoreRequest(BaseModel):
    ignored: bool = True


class PeopleMergeRequest(BaseModel):
    target_person_id: int
    source_person_ids: list[int] = Field(..., min_length=1)


class PeopleDifferentRequest(BaseModel):
    person_ids: list[int] = Field(..., min_length=2, max_length=2)


class PeopleDifferentUndoRequest(BaseModel):
    face_ids: list[int] = Field(..., min_length=2, max_length=2)


class PeopleExportItem(BaseModel):
    id: Optional[int] = None
    name: str = Field(..., min_length=1)
    file_ids: list[int] = Field(..., min_length=1)


class PeopleExportRequest(BaseModel):
    destination_root: str = Field(..., min_length=1)
    mode: Literal["hardlink", "copy", "move"] = "hardlink"
    people: list[PeopleExportItem] = Field(..., min_length=1)


class CrossGeocodeRequest(BaseModel):
    points: list[list[float]] = Field(..., min_length=1)


class CrossEventApplyItem(BaseModel):
    name: str = Field(..., min_length=1)
    anchor_file_ids: list[int] = Field(default_factory=list)
    companion_file_ids: list[int] = Field(default_factory=list)


class CrossEventApplyRequest(BaseModel):
    target_folder: str = Field(..., min_length=1)
    companion_mode: Literal["hardlink", "move", "copy"] = "hardlink"
    events: list[CrossEventApplyItem] = Field(..., min_length=1)


class AiReviewCancelFilesRequest(BaseModel):
    file_ids: list[int] = Field(..., min_length=1)
    fallback_folder: Optional[str] = None
    use_root_fallback: bool = True


class AiReviewCancelFolderRequest(BaseModel):
    folder_path: str = Field(..., min_length=1)
    fallback_folder: Optional[str] = None
    use_root_fallback: bool = True
    include_videos: bool = True


class VaultSetupRequest(BaseModel):
    """鍵付きフォルダを新しく作る。予備の鍵は、画面で控えてもらったもの。"""
    password: str
    spare_key: str


class VaultOpenRequest(BaseModel):
    """鍵付きフォルダを開く。パスワードか、予備の鍵のどちらか。"""
    password: str = ""
    spare_key: str = ""


class VaultPasswordRequest(BaseModel):
    password: str


class VaultRestoreRequest(BaseModel):
    item_ids: list[int]
