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

export type SimilarGroup = {
  id: string
  count: number
  best_id: number | null
  items: FileItem[]
}

export type SimilarResponse = TruncationInfo & {
  distance: number
  groups: SimilarGroup[]
  /** 実際に比較した件数 */
  scanned: number
}

export type DuplicateGroup = {
  /** ハッシュとサイズの組。同一ハッシュでもサイズ違いは別グループ */
  key: string
  hash: string
  size: number
  count: number
  items: FileItem[]
}

export type DuplicatesResponse = {
  groups: DuplicateGroup[]
  use_full_hash: boolean
  /** 完全ハッシュが未計算の重複候補ファイル数 */
  pending_full_hash: number
}
