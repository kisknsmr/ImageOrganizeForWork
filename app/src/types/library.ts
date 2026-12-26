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
  /** ゴミ箱の写真だけ: 捨てる前の場所。古い記録には無い */
  trashed_from?: string | null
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
  /** フォルダにあるのに、まだ記録が無い件数 */
  new_on_disk: number
  /** 記録はあるのに、その場所に見つからない件数 */
  missing_on_disk: number
  total: number
  /** 登録済みのうち、まだ仕分けていない（_AI_・_MY_ フォルダの外にある）件数 */
  unsorted: number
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
  /** 開発者モード: _AI_ フォルダも取り込みと AI 自動分類の対象にするか */
  include_ai_folders: boolean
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

/** どの画面のサムネイルからも右プレビューペインへ渡せる共通ターゲット */
export type PreviewTarget = {
  id: number
  path: string
  filename: string
  extension?: string
  size?: number
  mtime?: number
  content_type?: string | null
  triage_status?: 'keep' | 'discard' | 'skip' | null
  blur_score?: number | null
  quality_score?: number | null
  /** AI カテゴリー名・人物名・イベント名などの補足コンテキスト */
  contextLabel?: string
  /** スコアや引き寄せ元などのバッジ文字列 */
  contextBadge?: string
}

/** GET /api/files/{id}/info — プレビューペイン用のファイル詳細（EXIF・カメラ・GPS 含む） */
export type FileInfo = {
  id: number
  path: string
  filename: string
  extension: string
  content_type: string
  parent_folder?: string
  triage_status?: 'keep' | 'discard' | 'skip' | null
  blur_score?: number | null
  quality_score?: number | null
  /** ディスク上に実在するか。false ならサイズ・寸法は当てにならない */
  exists: boolean
  size: number
  mtime: number
  width: number | null
  height: number | null
  taken_at?: number | null
  camera?: string | null
  lens?: string | null
  focal_length?: string | null
  aperture?: string | null
  shutter_speed?: string | null
  iso?: number | null
  lat?: number | null
  lon?: number | null
  place_name?: string | null
}
