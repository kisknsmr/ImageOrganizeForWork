import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api } from '../api/client'
import { useToast } from './useToast'

export const KIND_LABELS: Record<string, string> = {
  scan: 'スキャン',
  analyze: '解析',
  preprocess: '振り分け',
  empty_dirs: '空フォルダ削除',
  full_hash: '中身の見比べ',
  ai_embed: 'AI 特徴解析',
  face_scan: '顔スキャン',
  ai_move: 'フォルダ移動',
  ai_undo: '移動の取り消し',
  people_export: '人物フォルダ出力',
  people_undo: '人物出力の取り消し',
  exif_scan: '撮影日時・GPS 取得',
  geocode: '場所名（GPS）取得',
  cross_move: 'イベントまとめ',
}

export function getJobActiveLabel(kind?: string): string {
  switch (kind) {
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
    default:
      return 'スキャン中'
  }
}

/**
 * バックグラウンドジョブ(scan/analyze/preprocess/ai_move等)の状態をポーリングし、
 * running: true → false の遷移を検知して完了トーストを出す。
 * ジョブが数秒未満で終わるケース（例: 少数ファイルの振り分け）でも
 * 開始直後に一度即座に再取得することで、進捗ポーリング(2000ms間隔)の
 * 取りこぼしを減らす。
 */
export function useJobStatus() {
  const toast = useToast()
  const status = useQuery({
    queryKey: ['scanStatus'],
    queryFn: api.scanStatus,
    refetchInterval: (query) => (query.state.data?.running ? 350 : 2000),
  })

  const wasRunning = useRef(false)

  useEffect(() => {
    const running = status.data?.running ?? false
    if (wasRunning.current && !running) {
      const label = status.data?.kind ? (KIND_LABELS[status.data.kind] ?? status.data.kind) : 'ジョブ'
      if (status.data?.error) {
        toast.error(status.data.error, `${label}でエラー`)
      } else if (status.data?.kind !== 'full_hash') {
        // 中身の見比べは画面が自動で始めたもの。結果は一覧にそのまま出るので知らせない
        toast.success(status.data?.message ?? '完了しました', `${label}完了`)
      }
    }
    wasRunning.current = running
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status.data?.running, status.data?.message, status.data?.error, status.data?.kind])

  const jobRunning = status.data?.running ?? false
  const jobKindLabel = getJobActiveLabel(status.data?.kind)

  return { status, jobRunning, jobKindLabel, refetchStatus: status.refetch }
}
