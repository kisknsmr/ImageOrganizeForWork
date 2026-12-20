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
