// 画面とサーバーの間でやり取りするデータの形: まとめて移す
import type { CrossFolderCandidate } from './crossEvent'

export type BulkFoldersResponse = {
  folders: CrossFolderCandidate[]
  /** 新しいフォルダを作る場所 */
  new_folder_root: string
  /** 自分で作ったフォルダに付ける印（_MY_） */
  my_folder_prefix: string
}

export type BulkPhoto = {
  id: number
  filename: string
  /** 撮影日「2026-12-07」。分からなければ null */
  day: string | null
  /** 分類する前のフォルダ（BulkPhotosResponse.homes の番号）。動かしていなければ null */
  home: number | null
}

export type BulkPhotosResponse = {
  folder: string
  photos: BulkPhoto[]
  homes: string[]
}

export type BulkSimilarResponse = {
  /** 見本が足りず、似ているかどうかを計算できないとき false */
  ready: boolean
  /** 見本として使えた枚数 */
  sample_count: number
  min_samples: number
  /** 似ている写真の番号と点数 */
  scores: Record<string, number>
}

/** 行き先。今あるフォルダか、新しく作るフォルダ */
export type BulkMoveTarget =
  | { destination: string }
  | { new_folder: string; exclude_from_ai: boolean }

/** 移動が終わったときの結果（ジョブの result） */
export type BulkMoveResult = {
  batch_id: string | null
  moved: number
  already_in_place: number
  failed_ids: number[]
  folders: Array<{ name: string; path: string; moved: number }>
}
