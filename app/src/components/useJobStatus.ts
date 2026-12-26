import { useQuery } from '@tanstack/react-query'
import { useEffect, useEffectEvent, useRef } from 'react'
import { api } from '../api/client'
import type { ScanJob } from '../types'
import { useToast } from './useToast'

export const KIND_LABELS: Record<string, string> = {
  scan: 'スキャン',
  auto_scan: 'フォルダの変化の反映',
  analyze: '解析',
  preprocess: '振り分け',
  empty_dirs: '空フォルダ削除',
  full_hash: '中身の見比べ',
  ai_embed: 'AI 特徴解析',
  face_scan: '顔スキャン',
  ai_move: 'フォルダ移動',
  bulk_move: 'まとめて移動',
  ai_undo: '移動の取り消し',
  people_export: '人物フォルダ出力',
  people_undo: '人物出力の取り消し',
  exif_scan: '撮影日時・GPS 取得',
  geocode: '場所名（GPS）取得',
  cross_move: 'イベントまとめ',
  vault_put: '鍵付きフォルダへの移動',
  vault_restore: '鍵付きフォルダからの取り出し',
}

/** 終わったあと、画面下の進み具合の欄（JobProgressDock）に結果をしばらく出すもの */
export const STICKY_DONE_KINDS = new Set([
  'scan',
  'auto_scan',
  'ai_move',
  'bulk_move',
  'ai_undo',
  'people_export',
  'people_undo',
  'cross_move',
  'geocode',
  'vault_put',
  'vault_restore',
])

export function getJobActiveLabel(kind?: string): string {
  switch (kind) {
    case 'auto_scan':
      return 'フォルダの変化を確認中'
    case 'analyze':
      return '解析中'
    case 'preprocess':
      return '仕分け中'
    case 'empty_dirs':
      return '空フォルダ削除中'
    case 'full_hash':
      return '中身を見比べています'
    case 'ai_embed':
      return 'AI 特徴解析中'
    case 'face_scan':
      return '顔スキャン中'
    case 'ai_move':
    case 'bulk_move':
      return 'フォルダ移動中'
    case 'ai_undo':
      return '元に戻しています'
    case 'people_export':
      return '人物フォルダ出力中'
    case 'people_undo':
      return '出力を取り消し中'
    case 'exif_scan':
      return 'EXIF 取得中'
    case 'geocode':
      return '場所名を取得中'
    case 'cross_move':
      return 'イベントまとめ中'
    case 'vault_put':
      return '鍵付きフォルダへしまっています'
    case 'vault_restore':
      return '元の場所へ戻しています'
    default:
      return 'スキャン中'
  }
}

/**
 * ジョブが終わるたびに 1 回だけ呼ぶ。
 *
 * 「実行中 → 終了」の変化ではなく、終わった時刻が変わったかで見分ける。
 * 数十枚の移動などは一瞬で終わり、画面が一度も「実行中」を見ないことがあるため。
 */
export function useOnJobFinished(job: ScanJob | undefined, onFinish: (job: ScanJob) => void) {
  // 画面を開いた時点の値。それより前に終わっていたジョブは知らせない
  const seen = useRef<number | null | undefined>(undefined)
  const notify = useEffectEvent(() => {
    if (job) onFinish(job)
  })
  const loaded = job !== undefined
  const finishedAt = job?.finished_at ?? null
  useEffect(() => {
    if (!loaded) return
    const isNew = seen.current !== undefined && finishedAt !== null && finishedAt !== seen.current
    seen.current = finishedAt
    if (isNew) notify()
  }, [loaded, finishedAt])
}

/** 時間のかかる処理（取り込み・解析・移動など）の状態を見張り、終わったら結果を知らせる */
export function useJobStatus() {
  const toast = useToast()
  const status = useQuery({
    queryKey: ['scanStatus'],
    queryFn: api.scanStatus,
    refetchInterval: (query) => (query.state.data?.running ? 350 : 2000),
  })

  useOnJobFinished(status.data, (job) => {
    const label = KIND_LABELS[job.kind] ?? job.kind
    if (job.error) {
      toast.error(job.error, `${label}でエラー`)
    } else if (job.kind !== 'full_hash' && !STICKY_DONE_KINDS.has(job.kind)) {
      // 中身の見比べは画面が自動で始めたもの。結果は一覧にそのまま出るので知らせない。
      // 画面下の欄に結果が出るものも、同じ文を 2 か所に出さない
      toast.success(job.message, `${label}完了`)
    }
  })

  const jobRunning = status.data?.running ?? false
  const jobKindLabel = getJobActiveLabel(status.data?.kind)

  return { status, jobRunning, jobKindLabel, refetchStatus: status.refetch }
}
