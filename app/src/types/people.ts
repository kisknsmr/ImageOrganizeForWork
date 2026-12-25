// 画面とサーバーの間でやり取りするデータの形: 顔認識・人物クラスタリング（Phase 2）
import type { AiMoveBatch } from './ai'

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

/** 高精度モード（2 つ目の顔 AI の特徴も使って見分ける） */
export type PeopleHighQuality = {
  enabled: boolean
  /** まだ読み直していない、顔のある写真の枚数 */
  pending_files: number
  /** 入になっていて、全部の顔の準備ができている */
  active: boolean
  /** 今使っている AI に合う「厳しさ」のおすすめ */
  recommended_similarity: number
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
  high_quality: PeopleHighQuality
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
  /** 再グルーピングしても、組み直されない人（名前付き・統合した人・フォルダを作った人など） */
  kept: boolean
  has_folder: boolean
  representative_face_id: number | null
  face_count: number
  photo_count: number
  file_ids: number[]
  /** 「移動」で人物フォルダへ入れた写真。出力の対象には入らない */
  foldered_file_ids: number[]
  items: PersonSampleItem[]
}

export type PeopleMergeResult = {
  ok: boolean
  target_person_id: number
  merge_id: number
  merged_faces: number
  moved_files: number
  failed_files: number
}

/** これまでの統合 1 回分 */
export type PeopleMerge = {
  id: number
  created_at: number
  target_name: string
  source_names: string[]
  face_count: number
  file_count: number
  can_undo: boolean
}

export type SamePersonSide = {
  id: number
  name: string
  is_named: boolean
  photo_count: number
  faces: Array<{ id: number; photo_id: number }>
}

/** 「同じ人かも？」の 1 組 */
export type SamePersonPair = {
  similarity: number
  /** 同じ写真に一緒に写っている枚数 */
  together: number
  a: SamePersonSide
  b: SamePersonSide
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
