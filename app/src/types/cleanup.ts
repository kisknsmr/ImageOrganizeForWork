// 画面とサーバーの間でやり取りするデータの形: 整理の候補（ピンボケ・極小・類似・重複）
import type { FileItem } from './library'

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

/** 似た写真・同じ写真の 1 組。best_id は「残す」のおすすめ */
export type PhotoGroup = {
  id: string
  count: number
  best_id: number | null
  items: FileItem[]
  /** 重複だけ: ファイルの最後まで比べて、同じだと確かめたか */
  verified?: boolean
}

export type SimilarResponse = TruncationInfo & {
  distance: number
  groups: PhotoGroup[]
  /** 実際に比較した件数 */
  scanned: number
}

export type DuplicatesResponse = {
  groups: PhotoGroup[]
  /** まだ最後まで比べていない写真の数 */
  pending_full_hash: number
}
