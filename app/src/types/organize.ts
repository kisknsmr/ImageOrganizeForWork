// 画面とサーバーの間でやり取りするデータの形: スマート整理（日時イベントまとめ）
import type { FileItem } from './library'

export type OrganizeGroup = {
  id: string
  suggested_name: string
  start_time: string | null
  end_time: string | null
  count: number
  file_ids: number[]
  items: FileItem[]
}

/** まとめ方。day は 1 日ごと、gap は写真のない時間が続いたら分ける */
export type OrganizeUnit = 'day' | 'gap'

export type OrganizePreview = {
  unit: OrganizeUnit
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
  /** 元に戻すときの番号。1 枚も動かなければ null */
  batch_id: string | null
  moved: number
  failed_ids: number[]
  folders: Array<{ name: string; path: string; moved: number; failed_ids: number[]; error?: string }>
}
