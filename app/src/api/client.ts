import type {
  AiCapabilities,
  AiCategoryApplyResult,
  AiDiscoverResponse,
  AiMovePlan,
  AiPlacesResponse,
  AiRegroupResponse,
  AiMoveBatch,
  AiReviewCancelResult,
  AiReviewFilesResponse,
  AiReviewFoldersResponse,
  AiUndoResult,
  AppSettings,
  BlurryResponse,
  BrowseFolders,
  BrowsePhotos,
  BulkFoldersResponse,
  BulkMoveTarget,
  BulkPhotosResponse,
  BulkSimilarResponse,
  CrossCompanionMode,
  CrossEventsPreviewResponse,
  CrossFoldersResponse,
  CrossPullSource,
  DuplicatesResponse,
  EmptyDirsCheck,
  FileInfo,
  FolderList,
  JudgeFilter,
  JudgeItem,
  LibraryClearResult,
  LibraryClearScope,
  LibraryStats,
  OrganizeApplyResult,
  OrganizeCapabilities,
  OrganizePreview,
  OrganizeUnit,
  PagedFiles,
  PeopleCapabilities,
  PeopleExportMode,
  PeopleExportResult,
  PeopleHighQuality,
  PeopleListResponse,
  PeopleMerge,
  PeopleMergeResult,
  PeopleUndoResult,
  PreprocessCheck,
  PreprocessMode,
  SamePersonPair,
  ScanCheck,
  ScanJob,
  SimilarResponse,
  TinyResponse,
  VaultCheck,
  VaultItems,
  VaultStatus,
} from '../types'

export const API_PORT = import.meta.env.VITE_API_PORT ?? '18765'
export const API_BASE = `http://127.0.0.1:${API_PORT}`

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    })
  } catch (cause) {
    throw new Error(
      `APIサーバー(${API_BASE})に接続できません。バックエンド(uvicorn)が起動しているか確認してください。`,
      { cause },
    )
  }
  if (!res.ok) {
    // FastAPI は失敗理由を JSON の detail に入れて返す。拾えれば表示する。
    let detail = ''
    try {
      const body = (await res.clone().json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = body.detail
      else if (body.detail != null) detail = JSON.stringify(body.detail)
    } catch {
      // JSON でない/本文なし → ステータス文言にフォールバック
    }
    throw new Error(detail ? `${detail} (HTTP ${res.status})` : `HTTP ${res.status} ${res.statusText}`)
  }
  return (await res.json()) as T
}

export const api = {
  health: () => request<{ ok: boolean; version: string; stats: LibraryStats }>('/api/health'),
  stats: () => request<LibraryStats>('/api/library/stats'),
  /** auto = アプリを開いたときの自動の取り込み（見つからない写真の記録を消さない） */
  scanStart: (rootPath: string, includeVideos = false, auto = false) =>
    request<ScanJob>('/api/scan/start', {
      method: 'POST',
      body: JSON.stringify({ root_path: rootPath, include_videos: includeVideos, auto }),
    }),
  scanStatus: () => request<ScanJob>('/api/scan/status'),
  /** 直前のジョブ結果の表示を消す（実行中は 409） */
  jobsReset: () => request<ScanJob>('/api/jobs/reset', { method: 'POST' }),
  /** 実行中のジョブを一時停止（バッチ境界で効く） */
  jobsPause: () => request<ScanJob>('/api/jobs/pause', { method: 'POST' }),
  jobsResume: () => request<ScanJob>('/api/jobs/resume', { method: 'POST' }),
  /** 実行中のジョブを中止。処理済みの分は DB に残る */
  jobsCancel: () => request<ScanJob>('/api/jobs/cancel', { method: 'POST' }),
  scanCheck: (rootPath: string, includeVideos = false) =>
    request<ScanCheck>(
      `/api/scan/check?root_path=${encodeURIComponent(rootPath)}&include_videos=${includeVideos ? 'true' : 'false'}`,
    ),
  analyzeStart: () => request<{ started: boolean; message?: string; job: ScanJob }>('/api/analyze/start', { method: 'POST' }),
  analyzeReset: (rootPath: string) =>
    request<{ reset: number }>('/api/analyze/reset', { method: 'POST', body: JSON.stringify({ root_path: rootPath }) }),
  /** 前回の読み込み記録を消す。ディスク上のファイルは削除しない */
  libraryClear: (scope: LibraryClearScope) =>
    request<LibraryClearResult>('/api/library/clear', {
      method: 'POST',
      body: JSON.stringify({ scope }),
    }),
  preprocessStart: (rootPath: string, mode: PreprocessMode = 'incremental') =>
    request<ScanJob>('/api/preprocess/start', {
      method: 'POST',
      body: JSON.stringify({ root_path: rootPath, mode }),
    }),
  /** 振り分け対象の事前カウント。scanCheck とは対象範囲が異なる */
  preprocessCheck: (rootPath: string, mode: PreprocessMode = 'incremental') =>
    request<PreprocessCheck>(
      `/api/preprocess/check?root_path=${encodeURIComponent(rootPath)}&mode=${mode}`,
    ),
  /** 空フォルダの事前カウント（削除はしない） */
  emptyDirsCheck: (rootPath: string) =>
    request<EmptyDirsCheck>(`/api/preprocess/empty-dirs?root_path=${encodeURIComponent(rootPath)}`),
  /** 空フォルダを削除。連なった空フォルダは階層数に関係なくまとめて消える */
  emptyDirsRemove: (rootPath: string) =>
    request<ScanJob>('/api/preprocess/empty-dirs/remove', {
      method: 'POST',
      body: JSON.stringify({ root_path: rootPath }),
    }),
  files: (params: URLSearchParams) => request<PagedFiles>(`/api/files?${params.toString()}`),
  /** プレビューペイン用のファイル詳細（サイズ・寸法はディスクの実値） */
  fileInfo: (id: number) => request<FileInfo>(`/api/files/${id}/info`),
  triage: (id: number, action: 'keep' | 'discard' | 'skip' | null) =>
    request(`/api/files/${id}/triage`, { method: 'POST', body: JSON.stringify({ action }) }),
  moveToTrash: (id: number) => request(`/api/files/${id}/trash`, { method: 'POST' }),
  batchMoveToTrash: (fileIds: number[]) =>
    request<{ ok: boolean; moved: number; failed_ids: number[] }>('/api/files/batch-trash', {
      method: 'POST',
      body: JSON.stringify({ file_ids: fileIds }),
    }),
  /** ゴミ箱の写真を、捨てる前の場所へ戻す */
  batchRestore: (fileIds: number[]) =>
    request<{ ok: boolean; restored: number; failed_ids: number[] }>('/api/files/batch-restore', {
      method: 'POST',
      body: JSON.stringify({ file_ids: fileIds }),
    }),
  deleteFileRecord: (id: number) => request(`/api/files/${id}`, { method: 'DELETE' }),
  permanentDeleteCheck: (id: number) =>
    request<{ allowed: boolean; blocked_reason: string | null }>(`/api/files/${id}/permanent-delete-check`),
  permanentDelete: (id: number) => request(`/api/files/${id}/permanent-delete`, { method: 'POST' }),
  moveFile: (id: number, destinationFolder: string) =>
    request(`/api/files/${id}/move`, { method: 'POST', body: JSON.stringify({ destination_folder: destinationFolder }) }),
  batchMoveFile: (fileIds: number[], destinationFolder: string) =>
    request<{ ok: boolean; moved: number; failed_ids: number[] }>('/api/files/batch-move', {
      method: 'POST',
      body: JSON.stringify({ file_ids: fileIds, destination_folder: destinationFolder }),
    }),
  folders: () => request<FolderList>('/api/folders'),
  createFolder: (path: string) =>
    request<{ ok: boolean; path: string }>('/api/folders', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  openFolder: (path: string) =>
    request<{ ok: boolean; path: string }>('/api/folders/open', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  /** フォルダ別に整理: フォルダごとの枚数 */
  browseFolders: () => request<BrowseFolders>('/api/browse/folders'),
  /** フォルダ別に整理: 1 つのフォルダ（中のフォルダも含む）の写真 */
  browsePhotos: (opts: { folder: string; state: JudgeFilter; search: string; page: number; limit: number }) =>
    request<BrowsePhotos>(
      `/api/browse/photos?${new URLSearchParams({
        folder: opts.folder,
        state: opts.state,
        search: opts.search,
        page: String(opts.page),
        limit: String(opts.limit),
      })}`,
    ),
  /** まとめて決める。previous をそのまま渡し直すと元に戻る */
  judgeMany: (items: JudgeItem[]) =>
    request<{ ok: boolean; updated: number; previous: JudgeItem[] }>('/api/files/batch-triage', {
      method: 'POST',
      body: JSON.stringify({ items }),
    }),
  blurry: (threshold: number) => request<BlurryResponse>(`/api/blurry?threshold=${threshold}`),
  tiny: (maxSizeKb = 10) => request<TinyResponse>(`/api/tiny?max_size_kb=${maxSizeKb}`),
  settings: () => request<AppSettings>('/api/settings'),
  updateSettings: (payload: { trash_folder?: string; include_ai_folders?: boolean }) =>
    request<AppSettings>('/api/settings', { method: 'POST', body: JSON.stringify(payload) }),
  duplicates: () => request<DuplicatesResponse>('/api/duplicates'),
  duplicatesFullHashStart: () =>
    request<{ started: boolean; pending: number; message?: string; job: ScanJob }>(
      '/api/duplicates/full-hash/start',
      { method: 'POST' },
    ),
  similar: (distance = 5) => request<SimilarResponse>(`/api/similar?distance=${distance}`),
  organizeCapabilities: () => request<OrganizeCapabilities>('/api/organize/capabilities'),
  organizePreview: (unit: OrganizeUnit, gapHours = 6, minGroupSize = 1, maxItemsPerGroup = 8) =>
    request<OrganizePreview>(
      `/api/organize/preview?unit=${unit}&gap_hours=${gapHours}&min_group_size=${minGroupSize}&max_items_per_group=${maxItemsPerGroup}`,
    ),
  organizeApply: (destinationRoot: string, groups: Array<{ name: string; file_ids: number[] }>) =>
    request<OrganizeApplyResult>('/api/organize/apply', {
      method: 'POST',
      body: JSON.stringify({ destination_root: destinationRoot, groups }),
    }),
  aiCapabilities: (includeVideos = false) =>
    request<AiCapabilities>(`/api/ai/capabilities?include_videos=${includeVideos ? 'true' : 'false'}`),
  aiEmbedStart: (includeVideos = false) =>
    request<{ started: boolean; pending?: number; message?: string; job: ScanJob }>(
      `/api/ai/embed/start?include_videos=${includeVideos ? 'true' : 'false'}`,
      { method: 'POST' },
    ),
  aiEmbedReset: () => request<{ ok: boolean; cleared: number }>('/api/ai/embed/reset', { method: 'POST' }),
  aiDiscoverCategories: (opts: {
    minScore?: number
    minCategoryCount?: number
    includeUnknownClusters?: boolean
    onlyUnsorted?: boolean
    includeVideos?: boolean
    maxPreviewItems?: number
    photosPerGroup?: number
    learnFolders?: boolean
    useContext?: boolean
    minConfidence?: number
  } = {}) => {
    const p = new URLSearchParams()
    if (opts.minScore != null) p.set('min_score', String(opts.minScore))
    if (opts.minCategoryCount != null) p.set('min_category_count', String(opts.minCategoryCount))
    if (opts.includeUnknownClusters != null)
      p.set('include_unknown_clusters', opts.includeUnknownClusters ? 'true' : 'false')
    if (opts.onlyUnsorted != null) p.set('only_unsorted', opts.onlyUnsorted ? 'true' : 'false')
    if (opts.includeVideos != null) p.set('include_videos', opts.includeVideos ? 'true' : 'false')
    if (opts.maxPreviewItems != null) p.set('max_preview_items', String(opts.maxPreviewItems))
    if (opts.photosPerGroup != null) p.set('photos_per_group', String(opts.photosPerGroup))
    if (opts.learnFolders != null) p.set('learn_folders', opts.learnFolders ? 'true' : 'false')
    if (opts.useContext != null) p.set('use_context', opts.useContext ? 'true' : 'false')
    if (opts.minConfidence != null) p.set('min_confidence', String(opts.minConfidence))
    return request<AiDiscoverResponse>(`/api/ai/categories/discover?${p.toString()}`)
  },
  /** よく行く場所と、名前を付けた場所 */
  aiPlaces: (includeVideos = false) =>
    request<AiPlacesResponse>(`/api/ai/places?include_videos=${includeVideos ? 'true' : 'false'}`),
  aiSavePlace: (place: { id?: number | null; name: string; lat: number; lon: number }) =>
    request<{ ok: boolean; id: number; name: string }>('/api/ai/places', {
      method: 'POST',
      body: JSON.stringify(place),
    }),
  aiDeletePlace: (id: number) =>
    request<{ ok: boolean; removed: boolean }>(`/api/ai/places/${id}`, { method: 'DELETE' }),
  /** 渡した写真だけを、条件を変えてまとめ直す（写真も記録も変えない） */
  aiRegroup: (
    fileIds: number[],
    opts: { photosPerGroup: number; minSimilarity: number; minCount: number },
  ) =>
    request<AiRegroupResponse>('/api/ai/categories/regroup', {
      method: 'POST',
      body: JSON.stringify({
        file_ids: fileIds,
        photos_per_group: opts.photosPerGroup,
        min_similarity: opts.minSimilarity,
        min_count: opts.minCount,
      }),
    }),
  aiAddConcept: (name: string, prompt?: string) =>
    request<{ ok: boolean; name: string; prompt?: string | null }>('/api/ai/concepts', {
      method: 'POST',
      body: JSON.stringify({ name, prompt: prompt || null }),
    }),
  aiDeleteConcept: (name: string) =>
    request<{ ok: boolean; removed: boolean }>(`/api/ai/concepts/${encodeURIComponent(name)}`, {
      method: 'DELETE',
    }),
  aiApplyCategories: (
    destinationRoot: string,
    categories: AiMovePlan[],
  ) =>
    request<AiCategoryApplyResult>('/api/ai/categories/apply', {
      method: 'POST',
      body: JSON.stringify({ destination_root: destinationRoot, categories }),
    }),
  aiApplyCategoriesStart: (
    destinationRoot: string,
    categories: AiMovePlan[],
  ) =>
    request<{ started: boolean; total: number; job: ScanJob }>('/api/ai/categories/apply/start', {
      method: 'POST',
      body: JSON.stringify({ destination_root: destinationRoot, categories }),
    }),
  aiUndoMoveBatch: (batchId: string) =>
    request<AiUndoResult>(`/api/ai/moves/${encodeURIComponent(batchId)}/undo`, {
      method: 'POST',
    }),
  aiUndoMoveBatchStart: (batchId: string) =>
    request<{ started: boolean; job: ScanJob }>(
      `/api/ai/moves/${encodeURIComponent(batchId)}/undo/start`,
      { method: 'POST' },
    ),
  /** 直近の移動（10 回ぶん）。aiUndoMoveBatchStart で元に戻せる */
  aiMoveHistory: () => request<{ batches: AiMoveBatch[] }>('/api/ai/moves/history'),
  bulkFolders: () => request<BulkFoldersResponse>('/api/bulk-move/folders'),
  bulkPhotos: (folder: string) =>
    request<BulkPhotosResponse>(`/api/bulk-move/photos?folder=${encodeURIComponent(folder)}`),
  bulkSimilar: (folder: string, sampleIds: number[], destination: string | null) =>
    request<BulkSimilarResponse>('/api/bulk-move/similar', {
      method: 'POST',
      body: JSON.stringify({ folder, sample_ids: sampleIds, destination }),
    }),
  bulkMoveStart: (fileIds: number[], target: BulkMoveTarget) =>
    request<{ started: boolean; destination: string; total: number }>('/api/bulk-move/start', {
      method: 'POST',
      body: JSON.stringify({ file_ids: fileIds, ...target }),
    }),
  aiReviewFolders: (includeVideos = false) =>
    request<AiReviewFoldersResponse>(
      `/api/ai/review/folders?include_videos=${includeVideos ? 'true' : 'false'}`,
    ),
  aiReviewFiles: (opts: {
    folderPath: string
    page?: number
    limit?: number
    search?: string
    includeVideos?: boolean
  }) => {
    const p = new URLSearchParams()
    p.set('folder_path', opts.folderPath)
    if (opts.page != null) p.set('page', String(opts.page))
    if (opts.limit != null) p.set('limit', String(opts.limit))
    if (opts.search) p.set('search', opts.search)
    if (opts.includeVideos != null) p.set('include_videos', opts.includeVideos ? 'true' : 'false')
    return request<AiReviewFilesResponse>(`/api/ai/review/files?${p.toString()}`)
  },
  aiReviewCancelFiles: (fileIds: number[], fallbackFolder?: string) =>
    request<AiReviewCancelResult>('/api/ai/review/cancel-files', {
      method: 'POST',
      body: JSON.stringify({
        file_ids: fileIds,
        fallback_folder: fallbackFolder || null,
        use_root_fallback: true,
      }),
    }),
  aiReviewCancelFolder: (folderPath: string, fallbackFolder?: string) =>
    request<AiReviewCancelResult>('/api/ai/review/cancel-folder', {
      method: 'POST',
      body: JSON.stringify({
        folder_path: folderPath,
        fallback_folder: fallbackFolder || null,
        use_root_fallback: true,
      }),
    }),
  peopleCapabilities: (includeVideos = false) =>
    request<PeopleCapabilities>(
      `/api/people/capabilities?include_videos=${includeVideos ? 'true' : 'false'}`,
    ),
  /** similarityThreshold が null なら、使っている AI に合うおすすめの値にする */
  peopleScanStart: (
    similarityThreshold: number | null,
    minFaces: number,
    mergeSimilar: boolean,
    includeVideos = false,
  ) =>
    request<{ started: boolean; pending?: number; message?: string; job: ScanJob }>(
      `/api/people/scan/start?${similarityThreshold === null ? '' : `similarity_threshold=${similarityThreshold}&`}min_faces=${minFaces}&merge_similar=${mergeSimilar}&include_videos=${includeVideos ? 'true' : 'false'}`,
      { method: 'POST' },
    ),
  peopleCluster: (similarityThreshold: number | null, minFaces: number, mergeSimilar: boolean) =>
    request<{
      ok: boolean
      total_faces: number
      people_count: number
      clustered_faces: number
      unassigned_faces: number
    }>('/api/people/cluster', {
      method: 'POST',
      body: JSON.stringify({
        similarity_threshold: similarityThreshold,
        min_faces: minFaces,
        merge_similar: mergeSimilar,
      }),
    }),
  peopleHighQuality: (enabled: boolean) =>
    request<PeopleHighQuality>('/api/people/high-quality', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),
  peopleList: (includeIgnored = false, includeVideos = false) =>
    request<PeopleListResponse>(
      `/api/people?include_ignored=${includeIgnored ? 'true' : 'false'}&include_videos=${includeVideos ? 'true' : 'false'}`,
    ),
  personRename: (personId: number, name: string) =>
    request<{ ok: boolean; id: number; name: string }>(`/api/people/${personId}/rename`, {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
  personIgnore: (personId: number, ignored: boolean) =>
    request<{ ok: boolean; id: number; ignored: boolean }>(`/api/people/${personId}/ignore`, {
      method: 'POST',
      body: JSON.stringify({ ignored }),
    }),
  peopleMerge: (targetPersonId: number, sourcePersonIds: number[]) =>
    request<PeopleMergeResult>('/api/people/merge', {
      method: 'POST',
      body: JSON.stringify({ target_person_id: targetPersonId, source_person_ids: sourcePersonIds }),
    }),
  peopleMerges: () => request<{ merges: PeopleMerge[] }>('/api/people/merges'),
  peopleMergeUndo: (mergeId: number) =>
    request<{ ok: boolean; restored_faces: number; returned_files: number; failed_files: number }>(
      `/api/people/merges/${mergeId}/undo`,
      { method: 'POST' },
    ),
  peopleSameCandidates: () =>
    request<{ total: number; pairs: SamePersonPair[] }>('/api/people/same-candidates'),
  /** 「別の人」と答える。返ってくる顔の番号は、答えを取り消すときに使う */
  peopleDifferent: (personIds: [number, number]) =>
    request<{ ok: boolean; face_ids: number[] }>('/api/people/different', {
      method: 'POST',
      body: JSON.stringify({ person_ids: personIds }),
    }),
  peopleDifferentUndo: (faceIds: number[]) =>
    request<{ ok: boolean }>('/api/people/different/undo', {
      method: 'POST',
      body: JSON.stringify({ face_ids: faceIds }),
    }),
  peopleExport: (
    destinationRoot: string,
    mode: PeopleExportMode,
    people: Array<{ id: number; name: string; file_ids: number[] }>,
  ) =>
    request<PeopleExportResult>('/api/people/export', {
      method: 'POST',
      body: JSON.stringify({ destination_root: destinationRoot, mode, people }),
    }),
  peopleExportStart: (
    destinationRoot: string,
    mode: PeopleExportMode,
    people: Array<{ id: number; name: string; file_ids: number[] }>,
  ) =>
    request<{ started: boolean; total: number; job: ScanJob }>('/api/people/export/start', {
      method: 'POST',
      body: JSON.stringify({ destination_root: destinationRoot, mode, people }),
    }),
  peopleUndoExport: (batchId: string) =>
    request<PeopleUndoResult>(`/api/people/export/${encodeURIComponent(batchId)}/undo`, {
      method: 'POST',
    }),
  peopleUndoExportStart: (batchId: string) =>
    request<{ started: boolean; job: ScanJob }>(
      `/api/people/export/${encodeURIComponent(batchId)}/undo/start`,
      { method: 'POST' },
    ),
  crossFolders: (includeVideos = false) =>
    request<CrossFoldersResponse>(
      `/api/cross-events/folders?include_videos=${includeVideos ? 'true' : 'false'}`,
    ),
  crossExifStart: (includeVideos = false) =>
    request<{ started: boolean; pending?: number; message?: string; job: ScanJob }>(
      `/api/cross-events/exif/start?include_videos=${includeVideos ? 'true' : 'false'}`,
      { method: 'POST' },
    ),
  crossEventsPreview: (opts: {
    targetFolder: string
    gapHours?: number
    windowHours?: number
    maxDistanceKm?: number
    minAnchorCount?: number
    pullFromAiFolders?: boolean
    pullSource?: CrossPullSource
    includeVideos?: boolean
    maxPreviewItems?: number
  }) => {
    const p = new URLSearchParams()
    p.set('target_folder', opts.targetFolder)
    if (opts.gapHours != null) p.set('gap_hours', String(opts.gapHours))
    if (opts.windowHours != null) p.set('window_hours', String(opts.windowHours))
    if (opts.maxDistanceKm != null) p.set('max_distance_km', String(opts.maxDistanceKm))
    if (opts.minAnchorCount != null) p.set('min_anchor_count', String(opts.minAnchorCount))
    if (opts.pullFromAiFolders != null)
      p.set('pull_from_ai_folders', opts.pullFromAiFolders ? 'true' : 'false')
    if (opts.pullSource != null) p.set('pull_source', opts.pullSource)
    if (opts.includeVideos != null) p.set('include_videos', opts.includeVideos ? 'true' : 'false')
    if (opts.maxPreviewItems != null) p.set('max_preview_items', String(opts.maxPreviewItems))
    return request<CrossEventsPreviewResponse>(`/api/cross-events/preview?${p.toString()}`)
  },
  crossGeocodeStart: (points: Array<[number, number]>) =>
    request<{ started: boolean; count: number; job: ScanJob }>('/api/cross-events/geocode/start', {
      method: 'POST',
      body: JSON.stringify({ points }),
    }),
  crossEventsApplyStart: (
    targetFolder: string,
    companionMode: CrossCompanionMode,
    events: Array<{ name: string; anchor_file_ids: number[]; companion_file_ids: number[] }>,
  ) =>
    request<{ started: boolean; total: number; job: ScanJob }>('/api/cross-events/apply/start', {
      method: 'POST',
      body: JSON.stringify({
        target_folder: targetFolder,
        companion_mode: companionMode,
        events,
      }),
    }),
  faceAvatarUrl: (faceId: number, size = 192) => `${API_BASE}/api/faces/${faceId}/avatar?size=${size}`,
  // --- 鍵付きフォルダ（token は開いたときにもらう合い札） ---
  vaultStatus: () => request<VaultStatus>('/api/vault/status'),
  vaultNewKey: () => request<{ spare_key: string }>('/api/vault/new-key', { method: 'POST' }),
  vaultSetup: (body: { password: string; spare_key: string }) =>
    request<{ token: string }>('/api/vault/setup', { method: 'POST', body: JSON.stringify(body) }),
  vaultOpen: (body: { password?: string; spare_key?: string }) =>
    request<{ token: string }>('/api/vault/open', { method: 'POST', body: JSON.stringify(body) }),
  vaultClose: () => request<{ ok: boolean }>('/api/vault/close', { method: 'POST' }),
  vaultTouch: (token: string) =>
    request<VaultStatus>('/api/vault/touch', { method: 'POST', headers: { 'X-Vault-Token': token } }),
  vaultPassword: (token: string, password: string) =>
    request<{ ok: boolean }>('/api/vault/password', {
      method: 'POST',
      headers: { 'X-Vault-Token': token },
      body: JSON.stringify({ password }),
    }),
  vaultItems: (token: string) =>
    request<VaultItems>('/api/vault/items', { headers: { 'X-Vault-Token': token } }),
  vaultCheck: (fileIds: number[]) =>
    request<VaultCheck>('/api/vault/check', { method: 'POST', body: JSON.stringify({ file_ids: fileIds }) }),
  vaultPut: (fileIds: number[]) =>
    request<ScanJob>('/api/vault/put', { method: 'POST', body: JSON.stringify({ file_ids: fileIds }) }),
  vaultRestore: (token: string, itemIds: number[]) =>
    request<ScanJob>('/api/vault/restore', {
      method: 'POST',
      headers: { 'X-Vault-Token': token },
      body: JSON.stringify({ item_ids: itemIds }),
    }),
  vaultThumbnailUrl: (token: string, id: number) =>
    `${API_BASE}/api/vault/items/${id}/thumbnail?token=${encodeURIComponent(token)}`,
  vaultPreviewUrl: (token: string, id: number, maxSize = 1920) =>
    `${API_BASE}/api/vault/items/${id}/preview?max_size=${maxSize}&token=${encodeURIComponent(token)}`,

  previewUrl: (id: number, maxSize?: number) =>
    maxSize
      ? `${API_BASE}/api/files/${id}/preview?max_size=${maxSize}`
      : `${API_BASE}/api/files/${id}/preview`,
  thumbnailUrl: (id: number) => `${API_BASE}/api/files/${id}/thumbnail`,
}

