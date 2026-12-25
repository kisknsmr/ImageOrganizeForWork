// 画面とサーバーの間でやり取りするデータの形: AI 自動カテゴリー発見・分類（Phase 1）

/** Phase 1: AI 自動カテゴリー発見・分類 */
export type AiEmbeddingStats = {
  model_name: string
  total: number
  embedded: number
  skipped?: number
  pending: number
  excluded_ai?: number
  excluded_videos?: number
}

export type AiMoveBatch = {
  batch_id: string
  count: number
  created_at: number
  categories: string[]
  destination_dir?: string
}

export type AiCapabilities = {
  available: boolean
  error?: string
  onnxruntime_version?: string
  providers: string[]
  gpu_accelerated: boolean
  accelerator: string
  model_id: string
  model_repo: string
  embedding_stats: AiEmbeddingStats
  recent_batches: AiMoveBatch[]
}

export type AiCategoryPreviewItem = {
  id: number
  filename: string
  path: string
  score: number
}

export type AiDiscoveredCategory = {
  id: string
  name: string
  source: 'builtin' | 'custom' | 'cluster' | 'regroup'
  count: number
  avg_score: number
  min_score: number
  max_score: number
  file_ids: number[]
  items: AiCategoryPreviewItem[]
}

/** 未分類の写真だけをまとめ直した結果 */
export type AiRegroupResponse = {
  categories: AiDiscoveredCategory[]
  remaining_count: number
  /** どの組にも入らなかった写真の見本 */
  remaining_items: AiDiscoveredCategory['items']
}

export type AiDiscoverResponse = {
  embedding_stats: AiEmbeddingStats
  analyzed_count: number
  categories: AiDiscoveredCategory[]
  unclassified_count: number
  unclassified_ids: number[]
  unclassified_items: AiCategoryPreviewItem[]
  available_concepts: Array<{ name: string; source: string }>
  destination_default: string
  ai_folder_prefix?: string
}

export type AiCategoryApplyResult = {
  ok: boolean
  batch_id: string | null
  moved: number
  failed_ids: number[]
  folders: Array<{
    name: string
    path: string
    moved: number
    failed_ids: number[]
    error?: string
  }>
}

export type AiUndoResult = {
  ok: boolean
  batch_id: string
  restored: number
  failed_ids: number[]
  removed_dirs: number
}

/** 分類確認ビュー（カテゴリー別の中身確認・個別キャンセル） */
export type AiReviewFolderKind = 'category' | 'mine' | 'event' | 'people'

export type AiReviewFolder = {
  path: string
  name: string
  display_name: string
  rel_path: string
  kind: AiReviewFolderKind
  parent_category: string | null
  file_count: number
  sub_folder_count: number
  undoable_count: number
  link_count: number
}

export type AiReviewFoldersResponse = {
  folders: AiReviewFolder[]
  root_path: string | null
}

export type AiReviewFileItem = {
  id: number
  path: string
  filename: string
  extension: string
  size: number
  mtime: number
  taken_at: number | null
  status: string | null
  triage_status: 'keep' | 'discard' | 'skip' | null
  blur_score: number | null
  content_type: 'image' | 'video'
  original_path: string | null
  original_folder: string | null
  is_link: boolean
  can_undo: boolean
  batch_id: string | null
  category_name: string | null
}

export type AiReviewFilesResponse = {
  folder_path: string
  total: number
  page: number
  limit: number
  undoable_total: number
  sync_info: { synced: number; relinked: number; inserted: number }
  items: AiReviewFileItem[]
}

export type AiReviewCancelResult = {
  ok: boolean
  folder_path?: string
  restored: number
  unlinked: number
  moved_fallback: number
  total_cancelled: number
  failed_ids: number[]
  removed_dirs: number
}
