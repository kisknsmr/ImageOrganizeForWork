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
  source: 'builtin' | 'custom' | 'cluster'
  count: number
  avg_score: number
  min_score: number
  max_score: number
  file_ids: number[]
  items: AiCategoryPreviewItem[]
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
