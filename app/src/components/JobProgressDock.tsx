import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { api } from '../api/client'
import { isQuietAutoScan } from '../types/jobs'
import { JobControls } from './JobControls'
import { Spinner } from './Spinner'
import { KIND_LABELS, STICKY_DONE_KINDS, getJobActiveLabel, useOnJobFinished } from './useJobStatus'
import { getApiErrorMessage, useToast } from './useToast'

type MoveResultFolder = { name?: string; path?: string; moved?: number; count?: number }

function extractCompletedFolder(result: Record<string, unknown> | null | undefined): string | null {
  if (!result || !Array.isArray(result.folders)) return null
  const folders = (result.folders as MoveResultFolder[]).filter((f) => typeof f?.path === 'string' && f.path)
  if (folders.length === 0) return null
  if (folders.length === 1) return folders[0].path!
  const first = folders[0].path!
  const sep = Math.max(first.lastIndexOf('\\'), first.lastIndexOf('/'))
  return sep > 0 ? first.slice(0, sep) : first
}

const CONTROLLABLE_KINDS = new Set([
  'analyze',
  'preprocess',
  'empty_dirs',
  'ai_embed',
  'face_scan',
  'ai_move',
  'bulk_move',
  'people_export',
  'exif_scan',
  'geocode',
  'cross_move',
  'vault_put',
  'vault_restore',
])

/**
 * 画面のどこにスクロールしていても常に見える、下部フローティング進捗ドック。
 * フォルダ移動・人物出力・Undo・AI 解析などの動作中ステータスをリアルタイム表示する。
 */
export function JobProgressDock() {
  const toast = useToast()
  const { pathname } = useLocation()
  const queryClient = useQueryClient()
  const status = useQuery({
    queryKey: ['scanStatus'],
    queryFn: api.scanStatus,
    refetchInterval: (query) => (query.state.data?.running ? 350 : 2000),
  })

  const [mountedAtSec] = useState(() => Date.now() / 1000)
  const [dismissedAt, setDismissedAt] = useState<number | null>(null)

  const job = status.data
  const running = job?.running ?? false
  const paused = job?.paused ?? false
  const finishedAt = job?.finished_at ?? null
  const kind = job?.kind

  // 任意のジョブ完了時に全体統計・AI/人物・写真の一覧を最新化する
  useOnJobFinished(job, () => {
    for (const key of [
      'stats',
      'ai-capabilities',
      'ai-discover',
      'people-capabilities',
      'people-list',
      'cross-folders',
      'cross-preview',
      'files',
      'folders',
      'browse-folders',
      'browse-photos',
      // 解析・移動・取り込みのあとは、掃除・品質チェックの結果も変わる
      'duplicates',
      'similar',
      'blurry',
      'tiny',
      'scanCheck',
      'emptyDirsCheck',
      'organize-preview',
      'move-history',
      'bulk-folders',
      'bulk-photos',
      'bulk-similar',
      'ai-review-folders',
      'ai-review-files',
      'vault-items',
    ]) {
      queryClient.invalidateQueries({ queryKey: [key] })
    }
  })

  const showDoneBanner =
    !running &&
    finishedAt != null &&
    finishedAt >= mountedAtSec &&
    kind != null &&
    STICKY_DONE_KINDS.has(kind) &&
    !isQuietAutoScan(job?.result) &&
    // 「フォルダ別に整理」は、移した結果と「元に戻す」を画面の中に出す。同じ知らせを重ねない
    !(pathname === '/organize' && kind === 'bulk_move' && !job?.error) &&
    dismissedAt !== finishedAt

  useEffect(() => {
    if (!showDoneBanner || finishedAt == null) return undefined
    const timer = window.setTimeout(() => {
      setDismissedAt(finishedAt)
    }, 8000)
    return () => window.clearTimeout(timer)
  }, [showDoneBanner, finishedAt])

  if (!job || (!running && !showDoneBanner)) {
    return null
  }

  const percent = job.percent ?? 0
  const current = job.current ?? 0
  const total = job.total ?? 0
  const hasError = Boolean(job.error)
  const completedFolder =
    !running && !hasError ? extractCompletedFolder(job.result as Record<string, unknown> | null) : null
  const title = running
    ? paused
      ? `${KIND_LABELS[job.kind] ?? job.kind}（一時停止中）`
      : getJobActiveLabel(job.kind)
    : hasError
      ? `${KIND_LABELS[job.kind] ?? job.kind}でエラー`
      : `${KIND_LABELS[job.kind] ?? job.kind}完了`

  return (
    <aside
      className={`job-dock ${running ? (paused ? 'paused' : 'running') : hasError ? 'error' : 'done'}`}
      role="status"
      aria-live="polite"
    >
      <div className="job-dock-head">
        <div className="job-dock-title-wrap">
          {running && !paused ? (
            <Spinner size={15} inline />
          ) : (
            <span className="job-dock-badge-dot" aria-hidden="true">
              {paused ? '❚❚' : hasError ? '!' : '✓'}
            </span>
          )}
          <strong className="job-dock-title">{title}</strong>
          <span className="job-dock-counts">
            {running ? `${percent}%` : hasError ? 'エラー' : '100%'}
            {total > 0 ? ` · ${current.toLocaleString()} / ${total.toLocaleString()} 件` : ''}
          </span>
        </div>

        <div className="job-dock-actions">
          {running && CONTROLLABLE_KINDS.has(job.kind) && (
            <JobControls paused={paused} onChanged={() => status.refetch()} />
          )}
          {completedFolder && (
            <button
              type="button"
              className="button ghost"
              onClick={() => {
                api
                  .openFolder(completedFolder)
                  .catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
              }}
              title={completedFolder}
            >
              フォルダを開く
            </button>
          )}
          {!running && (
            <button
              type="button"
              className="toast-close"
              aria-label="閉じる"
              onClick={() => setDismissedAt(finishedAt)}
            >
              ×
            </button>
          )}
        </div>
      </div>

      <p className="job-dock-message" title={job.message}>
        {job.message}
      </p>

      {running && (
        <div className="job-dock-bar">
          {total === 0 && percent === 0 ? (
            <progress max={100} />
          ) : (
            <progress value={percent} max={100} />
          )}
        </div>
      )}
    </aside>
  )
}
