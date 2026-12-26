import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { cleanFolderPath } from '../utils/folderDialog'
import { FolderPicker } from './FolderPicker'
import { JobControls } from './JobControls'
import { QueryState } from './QueryState'
import { Spinner } from './Spinner'
import { useClearLibrary } from './useClearLibrary'
import { useJobStatus } from './useJobStatus'
import { getApiErrorMessage, useToast } from './useToast'

export function ImportPanel() {
  const toast = useToast()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, staleTime: 5000 })
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings, staleTime: 60_000 })
  const clearLibrary = useClearLibrary()
  // null = 未編集（現在の対象フォルダを自動表示）。ユーザーが変更したときだけ state を使う
  const [pathInput, setPathInput] = useState<string | null>(null)
  const [folderValid, setFolderValid] = useState<boolean | null>(null)
  const [includeVideos, setIncludeVideos] = useState(false)
  const [analyzeNote, setAnalyzeNote] = useState<string | null>(null)
  const { status, jobRunning, jobKindLabel, refetchStatus } = useJobStatus()

  const currentLibraryPath = cleanFolderPath(stats.data?.root_path ?? '')
  const total = stats.data?.total ?? 0
  const rootPath = cleanFolderPath(pathInput ?? currentLibraryPath)
  const isSameLibrary =
    Boolean(currentLibraryPath) && rootPath.toLowerCase() === currentLibraryPath.toLowerCase()
  const isSwitchingLibrary = Boolean(currentLibraryPath) && Boolean(rootPath) && !isSameLibrary

  const startScan = useMutation({
    mutationFn: () => api.scanStart(rootPath, includeVideos),
    onSuccess: () => {
      setAnalyzeNote(null)
      setPathInput(null)
      toast.success(
        isSameLibrary
          ? '新規写真の差分取り込みを開始しました（既存の解析結果は保持されます）'
          : `対象フォルダ「${rootPath}」の取り込みを開始しました`,
        '取り込み',
      )
      refetchStatus()
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '取り込み開始に失敗しました')
    },
  })

  const startAnalyze = useMutation({
    mutationFn: api.analyzeStart,
    onSuccess: (res) => {
      if (res.started) {
        setAnalyzeNote(null)
        toast.success('重複・類似・ピンボケ用の解析を開始しました', '品質解析')
        refetchStatus()
      } else {
        const message = res.message ?? '解析対象はありません'
        setAnalyzeNote(message)
        toast.show({ message, title: '品質解析', variant: 'warning', duration: 6000 })
      }
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '品質解析の開始に失敗しました')
    },
  })

  const busy = startScan.isPending || startAnalyze.isPending || clearLibrary.isPending || jobRunning

  return (
    <>
      {jobRunning && (
        <div className="toolbar">
          <div className="toolbar-group">
            <span className="status-chip">
              <span className="status-dot" />
              {status.data?.paused ? '一時停止中' : jobKindLabel}
            </span>
            <span className="muted">{status.data?.message}</span>
            <span className="muted">{status.data?.percent ?? 0}%</span>
            {(status.data?.total ?? 0) > 0 && (
              <span className="muted">
                {(status.data?.current ?? 0).toLocaleString()} / {(status.data?.total ?? 0).toLocaleString()}
              </span>
            )}
          </div>
          <JobControls paused={status.data?.paused ?? false} onChanged={refetchStatus} />
          {(status.data?.percent ?? 0) === 0 ? (
            <progress max={100} />
          ) : (
            <progress value={status.data?.percent ?? 0} max={100} />
          )}
        </div>
      )}

      <article className="card">
        <div className="card-header">
          <h3>整理対象のフォルダ設定</h3>
          <span className="row" style={{ gap: 8 }}>
            {/* 分類済みの写真も動く設定。上のバーを出さないホームでも、ON のままだと気づけるようにする */}
            {settings.data?.include_ai_folders && (
              <Link
                to="/settings"
                className="library-target-badge pending"
                style={{ textDecoration: 'none' }}
                title="開発者モード: 仕分け済みの _AI_ フォルダも、自動分類でやり直します（クリックで設定を開く）"
              >
                _AI_ も自動分類
              </Link>
            )}
            {currentLibraryPath ? (
              <span className="library-target-badge active">設定済み</span>
            ) : (
              <span className="library-target-badge unset">未設定</span>
            )}
          </span>
        </div>

        <QueryState
          isLoading={status.isPending}
          isError={status.isError}
          error={status.error}
          isEmpty={false}
          loadingMessage="ジョブ状態を確認中..."
        />

        <FolderPicker
          value={pathInput ?? currentLibraryPath}
          onChange={setPathInput}
          disabled={busy}
          label="対象フォルダのパス"
          includeVideos={includeVideos}
          onValidChange={setFolderValid}
        />

        {isSwitchingLibrary && (
          <p className="muted md-body-small" style={{ color: 'var(--amber-hi)' }}>
            現在の対象フォルダ「{currentLibraryPath}」から「{rootPath}」へ切り替えて取り込みます。
          </p>
        )}

        <label className="ai-check-item">
          <input
            type="checkbox"
            checked={includeVideos}
            disabled={busy}
            onChange={(e) => setIncludeVideos(e.target.checked)}
          />
          <span>動画も取り込み対象に含める（OFF＝写真のみ取り込み・高速）</span>
        </label>

        <div className="row" style={{ justifyContent: 'space-between' }}>
          <div className="row">
            <button
              className="button btn-fixed-primary"
              type="button"
              disabled={!rootPath || folderValid === false || busy}
              onClick={() => startScan.mutate()}
            >
              {startScan.isPending ? <Spinner size={14} inline /> : null}
              {isSameLibrary
                ? '新規写真を取り込む（差分）'
                : isSwitchingLibrary
                  ? 'このフォルダへ切替して取込'
                  : 'このフォルダを対象にして取込'}
            </button>
            <button
              className="button secondary"
              type="button"
              disabled={busy || !currentLibraryPath}
              onClick={() => startAnalyze.mutate()}
              title="重複・類似・ピンボケ検出（掃除メニュー）に必要なハッシュ・ぼけスコアを計算します"
            >
              {startAnalyze.isPending ? <Spinner size={14} inline /> : null}
              重複・ブレ解析を実行
            </button>
          </div>

          {(total > 0 || Boolean(currentLibraryPath)) && (
            <button
              className="button danger"
              type="button"
              disabled={busy}
              onClick={() => clearLibrary.clear('all', { total, rootPath: currentLibraryPath })}
              title="DB 内のファイル記録・AI解析・顔認識・EXIFを完全に初期化します（ディスク上のファイルは消えません）"
            >
              {clearLibrary.isPending ? <Spinner size={14} inline /> : null}
              ライブラリを完全リセット
            </button>
          )}
        </div>

        <p className="muted md-body-small">
          ※仕分け済みのフォルダ（_AI_・_MY_）の写真もライブラリに入ります。自動分類では動かしません。
        </p>
        <p className="muted md-body-small">
          ※エクスプローラーで足した写真や移した写真は、アプリを開いたときに自動で反映します。すぐ反映するときは「新規写真を取り込む（差分）」を押します。消した写真の記録は、このボタンを押したときだけ消えます。
        </p>
        <p className="muted md-body-small">
          ※「重複・ブレ解析」は掃除・品質チェックの前に実行します。リセットしても写真そのものは消えません。
        </p>

        {status.data?.error && <p className="muted analyze-note">エラー: {status.data.error}</p>}
        {analyzeNote && <p className="muted analyze-note">{analyzeNote}</p>}
      </article>
    </>
  )
}
