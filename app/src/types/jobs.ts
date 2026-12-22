// 画面とサーバーの間でやり取りするデータの形: ジョブ（時間のかかる処理）の状態と、取込前の振り分け・空フォルダ削除の結果

export type PreprocessResult = {
  stopped: boolean
  moved: number
  skipped: number
  /** 振り分け対象の件数 */
  total: number
  /** フォルダ内の全ファイル数（ゴミ箱を除く）= total + already_sorted */
  all_files: number
  /** 既に正しいカテゴリにあり、動かす必要がなかった件数 */
  already_sorted: number
  /** まだ振り分けられていなかった件数 */
  unsorted: number
  /** 別カテゴリへ移し直すべきだった件数 */
  misplaced: number
  /** 実際に移し直した件数 */
  rechecked: number
  full: boolean
  pictures: number
  movies: number
  others: number
}

/** 空フォルダ削除の結果 */
export type EmptyDirsResult = {
  stopped: boolean
  /** 実際に削除できたフォルダ数 */
  removed: number
  /** 削除できなかったフォルダ数（判定後に中身が増えた・権限不足など） */
  failed: number
  /** 削除対象として見つかった数 */
  total: number
  /** 消したフォルダのうち、いちばん深かったものの階層 */
  max_depth: number
  /** 一緒に消した Thumbs.db などの残骸ファイル数 */
  junk_removed: number
}

export type JobResult = PreprocessResult | EmptyDirsResult

/** ジョブ結果はジョブ種別ごとに形が違うので、kind ではなく中身で見分ける */
export function isPreprocessResult(result: JobResult | null | undefined): result is PreprocessResult {
  return !!result && 'moved' in result
}

export function isEmptyDirsResult(result: JobResult | null | undefined): result is EmptyDirsResult {
  return !!result && 'removed' in result
}

export type ScanJob = {
  kind: string
  running: boolean
  /** 実行中だがユーザー操作で待機している */
  paused?: boolean
  current: number
  total: number
  percent: number
  message: string
  started_at?: number | null
  finished_at?: number | null
  error?: string | null
  result?: JobResult | null
}

/** 振り分けの走査モード。full はカテゴリフォルダの中も見直す */
export type PreprocessMode = 'incremental' | 'full'

/** GET /api/preprocess/check — 振り分け対象の事前カウント（実行結果の total と一致する） */
export type PreprocessCheck = {
  root_path: string
  valid: boolean
  /** 走査したファイル数 = total + already_sorted（差分モードではカテゴリ内を数えない） */
  all_files: number
  /** 振り分け対象 = unsorted + misplaced */
  total: number
  /** まだ振り分けられていない（カテゴリフォルダの外にある） */
  unsorted: number
  /** 既に振り分け済みだが、今の基準では別カテゴリに入るべきもの */
  misplaced: number
  /** 既に正しいカテゴリにあり、動かす必要がない件数 */
  already_sorted: number
  full: boolean
  pictures: number
  movies: number
  others: number
}

/** GET /api/preprocess/empty-dirs — 空フォルダの事前カウント */
export type EmptyDirsCheck = {
  root_path: string
  valid: boolean
  /** 削除できる空フォルダの数（連なっている場合は 1 つずつ数える） */
  total: number
  /** いちばん深い対象の階層 */
  max_depth: number
  /** 確認用の対象パス（root からの相対）。上限は 2,000 件 */
  samples: string[]
}
