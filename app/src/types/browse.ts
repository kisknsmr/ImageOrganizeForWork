// 画面とサーバーの間でやり取りするデータの形: フォルダ別に整理
import type { FolderCount } from '../utils/folderTree'
import type { FileItem } from './library'

/** 写真の判定 */
export type Judge = 'keep' | 'discard' | 'skip'

/** 判定での絞り込み。none = まだ判定していない */
export type JudgeFilter = 'all' | 'none' | Judge

export type BrowseFolders = { root_path: string | null; folders: FolderCount[] }

export type BrowsePhoto = FileItem & {
  /** 撮影日時（Unix 秒）。読み取れていなければ null */
  taken_at: number | null
}

export type BrowsePhotos = {
  page: number
  limit: number
  /** いまの絞り込みに合う枚数 */
  total: number
  counts: Record<JudgeFilter, number>
  /** 全ページぶんの写真の番号（撮った順） */
  ids: number[]
  /** 1 ページぶんの写真 */
  items: BrowsePhoto[]
}

export type JudgeItem = { id: number; action: Judge | null }
