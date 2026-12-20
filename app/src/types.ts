export type PreprocessResult = {
  stopped: boolean
  moved: number
  skipped: number
  /** 振り分け対象の件数 */
  total: number
  /** フォルダ内の全ファイル数（ゴミ箱を除く）= total + already_sorted */
  all_files: number
  /** 既に正しいカテゴリにあり、動かす必要がなかった件数 */
  already_sorted: number
  /** まだ振り分けられていなかった件数 */
  unsorted: number
  /** 別カテゴリへ移し直すべきだった件数 */
  misplaced: number
  /** 実際に移し直した件数 */
  rechecked: number
  full: boolean
  pictures: number
  movies: number
  others: number
}

/** 空フォルダ削除の結果 */
export type EmptyDirsResult = {
  stopped: boolean
  /** 実際に削除できたフォルダ数 */
  removed: number
  /** 削除できなかったフォルダ数（判定後に中身が増えた・権限不足など） */
  failed: number
  /** 削除対象として見つかった数 */
  total: number
  /** 消したフォルダのうち、いちばん深かったものの階層 */
  max_depth: number
  /** 一緒に消した Thumbs.db などの残骸ファイル数 */
  junk_removed: number
}

export type JobResult = PreprocessResult | EmptyDirsResult

/** ジョブ結果はジョブ種別ごとに形が違うので、kind ではなく中身で見分ける */
export function isPreprocessResult(result: JobResult | null | undefined): result is PreprocessResult {
  return !!result && 'moved' in result
}

export function isEmptyDirsResult(result: JobResult | null | undefined): result is EmptyDirsResult {
  return !!result && 'removed' in result
}

export type ScanJob = {
  kind: string
  running: boolean
  /** 実行中だがユーザー操作で待機している */
  paused?: boolean
  current: number
  total: number
  percent: number
  message: string
  started_at?: number | null
  finished_at?: number | null
  error?: string | null
  result?: JobResult | null
}

export type FileItem = {
  id: number
  path: string
  filename: string
  extension: string
  size: number
  mtime: number
  status: string
  hash_value?: string | null
  p_hash?: string | null
  blur_score?: number | null
  full_hash?: string | null
  quality_score?: number | null
  content_type?: string | null
  triage_status?: 'keep' | 'discard' | 'skip' | null
  is_best_in_group?: boolean
  scan_phase?: string | null
}

export type PagedFiles = {
  page: number
  limit: number
  total: number
  items: FileItem[]
}

export type ScanCheck = {
  root_path: string
  valid: boolean
  disk_count: number
  total: number
  analyzed: number
  unprocessed: number
  already_up_to_date: boolean
}

export type LibraryStats = {
  total: number
  analyzed: number
  unprocessed: number
  triaged: number
  trashed: number
  root_path?: string | null
}

export type OrganizeGroup = {
  id: string
  suggested_name: string
  start_time: string | null
  end_time: string | null
  count: number
  file_ids: number[]
  items: FileItem[]
}

export type OrganizePreview = {
  gap_hours: number
  min_group_size: number
  groups: OrganizeGroup[]
}

export type OrganizeCapabilities = {
  time: boolean
  content: boolean
  hybrid: boolean
  ai_dependencies_installed: boolean
}

export type OrganizeApplyResult = {
  ok: boolean
  moved: number
  failed_ids: number[]
  folders: Array<{ name: string; path: string; moved: number; failed_ids: number[]; error?: string }>
}

/** 一覧系エンドポイントが上限で打ち切られたかを伝える共通フィールド */
export type TruncationInfo = {
  /** 打ち切り前の候補総数 */
  available: number
  /** 適用された上限 */
  limit: number
  truncated: boolean
}

export type BlurryResponse = TruncationInfo & {
  items: FileItem[]
}

export type TinyResponse = TruncationInfo & {
  max_size_kb: number
  items: FileItem[]
}

export type SimilarGroup = {
  id: string
  count: number
  best_id: number | null
  items: FileItem[]
}

export type SimilarResponse = TruncationInfo & {
  distance: number
  groups: SimilarGroup[]
  /** 実際に比較した件数 */
  scanned: number
}

export type DuplicateGroup = {
  /** ハッシュとサイズの組。同一ハッシュでもサイズ違いは別グループ */
  key: string
  hash: string
  size: number
  count: number
  items: FileItem[]
}

export type DuplicatesResponse = {
  groups: DuplicateGroup[]
  use_full_hash: boolean
  /** 完全ハッシュが未計算の重複候補ファイル数 */
  pending_full_hash: number
}

export type AppSettings = {
  version: string
  root_path?: string | null
  trash_folder: string
  db_name: string
  defaults: {
    blur_threshold: number
    similarity_threshold: number
    max_similarity_distance: number
    min_file_size_kb: number
  }
  extensions: {
    image: string[]
    video: string[]
  }
  stats: LibraryStats
}


/** GET /api/folders — 移動先候補。UI 側でツリーに組み直して表示する */
export type FolderList = {
  folders: string[]
  root_path?: string | null
  /** 絶対パス → そのフォルダ直下のファイル数 */
  counts?: Record<string, number>
}

/** 読み込み記録の消去範囲。current = 現在のライブラリのみ / all = 全記録 */
export type LibraryClearScope = 'current' | 'all'

/** POST /api/library/clear の結果 */
export type LibraryClearResult = {
  /** 消したファイル記録の件数 */
  deleted: number
  /** 復元できなくなるため残したゴミ箱の件数 */
  kept_trash: number
  root_path: string | null
  scope: LibraryClearScope
}

/** 振り分けの走査モード。full はカテゴリフォルダの中も見直す */
export type PreprocessMode = 'incremental' | 'full'

/** GET /api/preprocess/check — 振り分け対象の事前カウント（実行結果の total と一致する） */
export type PreprocessCheck = {
  root_path: string
  valid: boolean
  /** 走査したファイル数 = total + already_sorted（差分モードではカテゴリ内を数えない） */
  all_files: number
  /** 振り分け対象 = unsorted + misplaced */
  total: number
  /** まだ振り分けられていない（カテゴリフォルダの外にある） */
  unsorted: number
  /** 既に振り分け済みだが、今の基準では別カテゴリに入るべきもの */
  misplaced: number
  /** 既に正しいカテゴリにあり、動かす必要がない件数 */
  already_sorted: number
  full: boolean
  pictures: number
  movies: number
  others: number
}

/** GET /api/preprocess/empty-dirs — 空フォルダの事前カウント */
export type EmptyDirsCheck = {
  root_path: string
  valid: boolean
  /** 削除できる空フォルダの数（連なっている場合は 1 つずつ数える） */
  total: number
  /** いちばん深い対象の階層 */
  max_depth: number
  /** 確認用に、対象パス（root からの相対）を先頭 20 件だけ */
  samples: string[]
}

/** GET /api/files/{id}/info — プレビューペイン用のファイル詳細 */
export type FileInfo = {
  id: number
  path: string
  filename: string
  extension: string
  content_type: string
  /** ディスク上に実在するか。false ならサイズ・寸法は当てにならない */
  exists: boolean
  size: number
  mtime: number
  width: number | null
  height: number | null
}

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

/** Phase 2: 顔認識・人物クラスタリング */
export type FaceScanStats = {
  model_name: string
  total: number
  scanned: number
  pending: number
  files_with_faces: number
  total_faces: number
  people_count: number
  excluded_videos?: number
}

export type PeopleCapabilities = {
  available: boolean
  error?: string | null
  opencv_version?: string
  model_id: string
  detector: string
  recognizer: string
  ai_people_prefix: string
  scan_stats: FaceScanStats
  destination_default: string
  recent_batches: AiMoveBatch[]
}

export type PersonSampleItem = {
  id: number
  face_id: number
  filename: string
  path: string
  score: number
}

export type PersonSummary = {
  id: number
  name: string
  is_named: boolean
  ignored: boolean
  representative_face_id: number | null
  face_count: number
  photo_count: number
  file_ids: number[]
  items: PersonSampleItem[]
}

export type PeopleListResponse = {
  people: PersonSummary[]
  scan_stats: FaceScanStats
  destination_default: string
  ai_people_prefix: string
}

export type PeopleExportMode = 'hardlink' | 'copy' | 'move'

export type PeopleExportResult = {
  ok: boolean
  batch_id: string | null
  mode: PeopleExportMode
  hardlinked: number
  copied: number
  moved: number
  skipped: number
  failed_ids: number[]
  folders: Array<{ name: string; path: string; count: number; error?: string }>
}

export type PeopleUndoResult = {
  ok: boolean
  batch_id: string
  restored: number
  removed_links: number
  failed_ids: number[]
  removed_dirs: number
}

/** Phase 3: 分類後フォルダ深掘り × 時間・場所クロス分類 */
export type ExifScanStats = {
  total: number
  scanned: number
  pending: number
  with_gps: number
  excluded_videos?: number
}

export type CrossFolderCandidate = {
  name: string
  theme_label: string
  path: string
  file_count: number
  sub_event_count: number
}

export type CrossFoldersResponse = {
  folders: CrossFolderCandidate[]
  exif_stats: ExifScanStats
  recent_batches: AiMoveBatch[]
}

export type CrossEventAnchorItem = {
  id: number
  filename: string
  path: string
  taken_at: string
}

export type CrossEventCompanionItem = {
  id: number
  filename: string
  path: string
  source: string
  taken_at: string
}

export type CrossEventSummary = {
  id: string
  suggested_name: string
  date: string
  start_time: string | null
  end_time: string | null
  lat: number | null
  lon: number | null
  place_name: string | null
  anchor_count: number
  companion_count: number
  anchor_file_ids: number[]
  companion_file_ids: number[]
  companion_breakdown: Array<{ source: string; count: number }>
  anchor_items: CrossEventAnchorItem[]
  companion_items: CrossEventCompanionItem[]
}

export type CrossEventsPreviewResponse = {
  target_folder: string
  theme_name: string
  sync_info: { synced: number; relinked: number; inserted: number }
  exif_stats: ExifScanStats
  anchor_total: number
  singletons_count: number
  uncached_gps_points: Array<[number, number]>
  events: CrossEventSummary[]
}

export type CrossCompanionMode = 'hardlink' | 'move' | 'copy'
