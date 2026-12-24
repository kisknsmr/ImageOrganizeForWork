// 画面とサーバーの間でやり取りするデータの形: 分類後フォルダ深掘り × 時間・場所クロス分類（Phase 3）
import type { AiMoveBatch } from './ai'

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
  is_ai_folder?: boolean
  /** 自分で作った印（_MY_）が付いたフォルダか */
  is_my_folder?: boolean
}

export type CrossPullSource = 'all' | 'unsorted' | 'ai_only'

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
