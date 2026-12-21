import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { API_PORT, api } from '../api/client'
import { isTauri } from '../utils/env'
import { cleanFolderPath, pickFolderDialog } from '../utils/folderDialog'
import { BrandIcon } from './icons'
import { Spinner } from './Spinner'
import { useClearLibrary } from './useClearLibrary'
import { useIncrementalScan } from './useIncrementalScan'
import { getJobActiveLabel } from './useJobStatus'
import { getApiErrorMessage, useToast } from './useToast'

/**
 * 全画面共通のトップバー。
 * 左: ブランド / 中央: 現在の対象フォルダ（コンテキストバー） / 右: API・ジョブ状態
 * どの機能画面にいても「今どのフォルダを対象にしているか」が常に分かり、
 * その場でフォルダ変更・差分取込・エクスプローラー表示・リセットができる。
 */
export function Topbar() {
  const navigate = useNavigate()
  const toast = useToast()
  const queryClient = useQueryClient()
  const clearLibrary = useClearLibrary()
  const incrementalScan = useIncrementalScan(false)

  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 5000 })
  const job = useQuery({
    queryKey: ['scanStatus'],
    queryFn: api.scanStatus,
    refetchInterval: (query) => (query.state.data?.running ? 500 : 3000),
  })

  const switchFolderMutation = useMutation({
    mutationFn: (nextPath: string) => api.scanStart(nextPath, false),
    onSuccess: (_res, nextPath) => {
      toast.info(`対象フォルダを「${nextPath}」へ切り替え、取り込みを開始しました`, '対象フォルダ')
      queryClient.invalidateQueries({ queryKey: ['scanStatus'] })
      queryClient.invalidateQueries({ queryKey: ['stats'] })
    },
    onError: (err) => {
      toast.error(getApiErrorMessage(err), '対象フォルダの切り替えに失敗しました')
    },
  })

  const rootPath = cleanFolderPath(stats.data?.root_path ?? '')
  const total = stats.data?.total ?? 0
  const running = job.data?.running ?? false
  const busy = running || incrementalScan.isPending || switchFolderMutation.isPending || clearLibrary.isPending

  const handleChangeFolder = async () => {
    if (!isTauri) {
      navigate('/import')
      return
    }
    try {
      const picked = await pickFolderDialog(rootPath)
      if (!picked) return
      const cleaned = cleanFolderPath(picked)
      if (!cleaned) return
      if (cleaned.toLowerCase() === rootPath.toLowerCase()) {
        incrementalScan.scanNew()
        return
      }
      const ok = window.confirm(
        `対象フォルダを以下へ切り替えて写真を取り込みますか？\n\n  ${cleaned}\n\n（元のフォルダのファイルは消えません）`,
      )
      if (ok) {
        switchFolderMutation.mutate(cleaned)
      }
    } catch (err) {
      toast.error(getApiErrorMessage(err), 'フォルダ選択ダイアログを開けませんでした')
    }
  }

  const handleOpenFolder = () => {
    if (!rootPath) return
    api
      .openFolder(rootPath)
      .catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  return (
    <header className="topbar">
      <Link to="/import" className="topbar-brand" title="ホーム（対象フォルダ）へ戻る">
        <span className="topbar-brand-icon">
          <BrandIcon size={28} />
        </span>
        <span className="topbar-brand-text">
          <span className="topbar-brand-name">
            Photo<b>Sort</b>X
          </span>
          <span className="topbar-brand-sub">LOCAL AI STUDIO</span>
        </span>
      </Link>

      <div
        className={`workspace-bar ${!rootPath ? 'unset' : ''}`}
        role="region"
        aria-label="現在の対象フォルダ"
      >
        <Link
          to="/import"
          className="workspace-bar-path-wrap"
          title={rootPath ? `対象フォルダ: ${rootPath}（クリックでホームを開く）` : '対象フォルダが未設定です（クリックして設定）'}
        >
          <span className="workspace-bar-tag">対象</span>
          <span className="workspace-bar-path">
            {rootPath || '対象フォルダ未設定 — 「変更」から選択してください'}
          </span>
          {rootPath && (
            <span className="workspace-bar-count">{total.toLocaleString()} 件</span>
          )}
        </Link>

        <div className="workspace-bar-actions">
          <button
            type="button"
            className={`wb-btn ${!rootPath ? 'primary' : ''}`}
            disabled={busy}
            onClick={() => void handleChangeFolder()}
            title="整理対象のフォルダを選択・変更する"
          >
            {switchFolderMutation.isPending ? <Spinner size={12} inline /> : null}
            <span>変更</span>
          </button>
          <button
            type="button"
            className="wb-btn"
            disabled={busy || !rootPath}
            onClick={() => incrementalScan.scanNew()}
            title="対象フォルダに新しく追加された写真だけを取り込む（既存解析は保持）"
          >
            {incrementalScan.isPending ? <Spinner size={12} inline /> : null}
            <span>差分取込</span>
          </button>
          <button
            type="button"
            className="wb-btn"
            disabled={!rootPath}
            onClick={handleOpenFolder}
            title="対象フォルダをエクスプローラーで開く"
          >
            <span>開く</span>
          </button>
          <button
            type="button"
            className="wb-btn danger"
            disabled={busy || (!rootPath && total === 0)}
            onClick={() => clearLibrary.clear('all', { total, rootPath })}
            title="ライブラリ記録を完全リセットして最初からやり直す（ディスク上のファイルは消えません）"
          >
            <span>リセット</span>
          </button>
        </div>
      </div>

      <div className="topbar-status">
        <span className={`api-led ${running ? 'busy' : ''}`} title={`ローカル API 127.0.0.1:${API_PORT}`}>
          <i aria-hidden="true" />
          <span className="api-led-text">
            {running
              ? `${getJobActiveLabel(job.data?.kind)} ${job.data?.percent ?? 0}%`
              : 'API 接続中'}
          </span>
        </span>
      </div>
    </header>
  )
}
