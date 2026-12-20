// 画面とサーバーの間でやり取りするデータの形: ライブラリ（ファイル一覧・統計・設定・フォルダ）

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
