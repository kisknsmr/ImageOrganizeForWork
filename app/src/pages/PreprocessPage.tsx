import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import { FolderPicker } from '../components/FolderPicker'
import { JobControls } from '../components/JobControls'
import { QueryState } from '../components/QueryState'
import { Spinner } from '../components/Spinner'
import { useJobStatus } from '../components/useJobStatus'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { isEmptyDirsResult, isPreprocessResult, type PreprocessMode } from '../types'
import { cleanFolderPath } from '../utils/folderDialog'

const PREPROCESS_ROOT_KEY = 'photosortx:preprocess-root'

function readSavedRoot(): string | null {
  try {
    return window.sessionStorage.getItem(PREPROCESS_ROOT_KEY)
  } catch {
    return null
  }
}

export function PreprocessPage() {
  const toast = useToast()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, staleTime: 5000 })
  const [pathInput, setPathInput] = useState<string | null>(() => readSavedRoot())
  const [folderValid, setFolderValid] = useState<boolean | null>(null)
  const [mode, setMode] = useState<PreprocessMode>('incremental')
  const { status, jobRunning, jobKindLabel, refetchStatus } = useJobStatus()

  const rawPath = pathInput ?? stats.data?.root_path ?? ''
  const rootPath = cleanFolderPath(rawPath)

  const handleRootChange = (next: string) => {
    const cleaned = cleanFolderPath(next)
    setPathInput(cleaned)
    try {
      if (cleaned) window.sessionStorage.setItem(PREPROCESS_ROOT_KEY, cleaned)
      else window.sessionStorage.removeItem(PREPROCESS_ROOT_KEY)
    } catch {
      // sessionStorage 不可環境では無視
    }
  }

  const [countedPath, setCountedPath] = useState('')
  useEffect(() => {
    const timer = setTimeout(() => setCountedPath(rootPath.trim()), 600)
    return () => clearTimeout(timer)
  }, [rootPath])

  const emptyDirs = useQuery({
    queryKey: ['emptyDirsCheck', countedPath],
    queryFn: () => api.emptyDirsCheck(countedPath),
    enabled: !!countedPath && !jobRunning,
  })

  const wasRunning = useRef(false)
  const refetchEmptyDirs = emptyDirs.refetch
  useEffect(() => {
    if (wasRunning.current && !jobRunning && countedPath) refetchEmptyDirs()
    wasRunning.current = jobRunning
  }, [jobRunning, countedPath, refetchEmptyDirs])

  const startPreprocess = useMutation({
    mutationFn: async () => {
      const scope =
        mode === 'full'
          ? '既に振り分け済みのファイルも分類を見直し、間違ったカテゴリにあるものは移し直します。\n'
          : 'カテゴリフォルダ(01/02/03)の中は対象外です（未振り分けのみ）。\n'
      const confirmed = window.confirm(
        `「${rootPath}」のファイルを画像/動画/その他に振り分けます。\n` +
          '  01 Pictures ／ 02 Movies ／ 03 Others\n' +
          scope +
          '元のサブフォルダ構成はそれぞれの下に保たれます（ファイルの移動です）。実行しますか？',
      )
      if (!confirmed) return null
      return api.preprocessStart(rootPath, mode)
    },
    onSuccess: (res) => {
      if (res) {
        toast.success('種類別振り分けを開始しました', '種類別に分ける')
        refetchStatus()
      }
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '振り分け開始に失敗しました')
    },
  })

  const removeEmptyDirs = useMutation({
    mutationFn: async () => {
      const found = emptyDirs.data?.total ?? 0
      const sample = (emptyDirs.data?.samples ?? []).slice(0, 10).join('\n  ')
      const more = found > (emptyDirs.data?.samples.length ?? 0) ? '\n  ...' : ''
      const confirmed = window.confirm(
        `「${rootPath}」の空フォルダ ${found.toLocaleString()} 個を削除します。\n` +
          '空フォルダだけが入れ子になっている場合は、何階層でもまとめて消えます。\n' +
          'ファイルが 1 つでも残っているフォルダは残します（ゴミ箱と 01/02/03 も残します）。\n' +
          (sample ? `\n削除するフォルダ:\n  ${sample}${more}\n` : '') +
          '\n実行しますか？',
      )
      if (!confirmed) return null
      return api.emptyDirsRemove(rootPath)
    },
    onSuccess: (res) => {
      if (res) {
        toast.success('空フォルダの削除を開始しました', '種類別に分ける')
        refetchStatus()
      }
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '空フォルダ削除に失敗しました')
    },
  })

  const dismissResult = useMutation({
    mutationFn: api.jobsReset,
    onSuccess: () => refetchStatus(),
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '結果表示を消せませんでした')
    },
  })

  const busy = startPreprocess.isPending || removeEmptyDirs.isPending || jobRunning
  const jobResult = jobRunning ? null : status.data?.result
  const preprocessResult =
    status.data?.kind === 'preprocess' && isPreprocessResult(jobResult) ? jobResult : null
  const emptyDirsResult =
    status.data?.kind === 'empty_dirs' && isEmptyDirsResult(jobResult) ? jobResult : null

  const emptyDirCount =
    countedPath && countedPath === rootPath.trim() && !emptyDirs.isFetching
      ? (emptyDirs.data?.total ?? null)
      : null

  return (
    <section className="page">
      <header className="page-header">
        <h2>種類別に分ける（画像・動画・その他）</h2>
        <p className="page-subtitle">
          元のサブフォルダ構成を保ったまま、01 Pictures / 02 Movies / 03 Others へ振り分けます。動画と写真を先に分離すると AI 分類も高速になります。
        </p>
      </header>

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

      {emptyDirsResult && (
        <article className="card result-card">
          <div className="card-header">
            <h3>空フォルダ削除の結果</h3>
            <button
              type="button"
              className="icon-button"
              title="この結果表示を消す"
              aria-label="結果を閉じる"
              disabled={dismissResult.isPending}
              onClick={() => dismissResult.mutate()}
            >
              ×
            </button>
          </div>
          <div className="kpi-grid cols-4">
            <div className="kpi-tile inset">
              <p className="kpi-label">対象</p>
              <p className="stat-value">{emptyDirsResult.total.toLocaleString()}</p>
            </div>
            <div className="kpi-tile inset">
              <p className="kpi-label">削除済み</p>
              <p className="stat-value">{emptyDirsResult.removed.toLocaleString()}</p>
            </div>
            <div className="kpi-tile inset">
              <p className="kpi-label">失敗</p>
              <p className="stat-value">{emptyDirsResult.failed.toLocaleString()}</p>
            </div>
            <div className="kpi-tile inset">
              <p className="kpi-label">最大の深さ</p>
              <p className="stat-value">{emptyDirsResult.max_depth.toLocaleString()}</p>
            </div>
          </div>
          <p className="muted md-body-small">
            {emptyDirsResult.stopped ? '中止しました。' : ''}
            入れ子になった空フォルダは深い階層からまとめて削除しています。
            {emptyDirsResult.junk_removed > 0
              ? ` Thumbs.db などの残骸 ${emptyDirsResult.junk_removed.toLocaleString()} 件も削除しました。`
              : ''}
          </p>
        </article>
      )}

      {preprocessResult && (
        <article className="card result-card">
          <div className="card-header">
            <h3>振り分け結果</h3>
            <button
              type="button"
              className="icon-button"
              title="この結果表示を消す"
              aria-label="結果を閉じる"
              disabled={dismissResult.isPending}
              onClick={() => dismissResult.mutate()}
            >
              ×
            </button>
          </div>
          <div className="kpi-grid cols-4">
            <div className="kpi-tile inset">
              <p className="kpi-label">全ファイル</p>
              <p className="stat-value">{preprocessResult.all_files.toLocaleString()}</p>
            </div>
            <div className="kpi-tile inset">
              <p className="kpi-label">移動済み</p>
              <p className="stat-value">{preprocessResult.moved.toLocaleString()}</p>
            </div>
            <div className="kpi-tile inset">
              <p className="kpi-label">振分済み（不要）</p>
              <p className="stat-value">{preprocessResult.already_sorted.toLocaleString()}</p>
            </div>
            <div className="kpi-tile inset">
              <p className="kpi-label">スキップ</p>
              <p className="stat-value">{preprocessResult.skipped.toLocaleString()}</p>
            </div>
          </div>
          <p className="muted md-body-small">
            内訳: 画像 {preprocessResult.pictures.toLocaleString()} 件 ・ 動画{' '}
            {preprocessResult.movies.toLocaleString()} 件 ・ その他{' '}
            {preprocessResult.others.toLocaleString()} 件
            {preprocessResult.rechecked > 0
              ? `（うち ${preprocessResult.rechecked.toLocaleString()} 件を再分類）`
              : ''}
          </p>
        </article>
      )}

      <article className="card">
        <QueryState
          isLoading={status.isPending}
          isError={status.isError}
          error={status.error}
          isEmpty={false}
          loadingMessage="ジョブ状態を確認中..."
        />
        <FolderPicker
          value={rawPath}
          onChange={handleRootChange}
          disabled={busy}
          label="振り分け対象フォルダ"
          countMode="preprocess"
          preprocessMode={mode}
          onValidChange={setFolderValid}
        />

        <div className="row" style={{ justifyContent: 'space-between' }}>
          <div className="view-mode-group" role="group" aria-label="走査モード">
            <button
              type="button"
              className={`view-mode-button ${mode === 'incremental' ? 'active' : ''}`}
              aria-pressed={mode === 'incremental'}
              onClick={() => setMode('incremental')}
              title="01/02/03 フォルダの中は見ない。未振り分けのファイルだけを対象にする"
            >
              差分（未振り分けのみ）
            </button>
            <button
              type="button"
              className={`view-mode-button ${mode === 'full' ? 'active' : ''}`}
              aria-pressed={mode === 'full'}
              onClick={() => setMode('full')}
              title="振り分け済みのファイルも分類を見直し、誤分類されたファイルを移し直す"
            >
              フル（再チェック含む）
            </button>
          </div>

          <button
            className="button btn-fixed-primary"
            type="button"
            disabled={!rootPath || folderValid === false || busy}
            onClick={() => startPreprocess.mutate()}
          >
            {startPreprocess.isPending ? <Spinner size={14} inline /> : null}
            画像・動画・その他へ振り分け
          </button>
        </div>

        <p className="muted md-body-small">
          {mode === 'full'
            ? '振り分け済みのファイルも拡張子を見直します。HEIC 対応追加後などに 03 Others に残った画像を正しい場所へ移せます。'
            : '01 Pictures / 02 Movies / 03 Others の中身は対象外とし、新しく置かれたファイルだけを振り分けます。'}
        </p>

        <div style={{ borderTop: '1px solid var(--line)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div className="row">
            <button
              className="button danger"
              type="button"
              disabled={!rootPath || busy || !emptyDirCount}
              onClick={() => removeEmptyDirs.mutate()}
            >
              {removeEmptyDirs.isPending ? <Spinner size={14} inline /> : null}
              空フォルダをまとめて削除
            </button>
            <span className="muted md-body-small">
              {!rootPath
                ? 'フォルダを選ぶと空フォルダ数を自動集計します'
                : emptyDirs.isError
                  ? '空フォルダ数を取得できませんでした'
                  : emptyDirCount === null
                    ? '空フォルダを確認中...'
                    : emptyDirCount > 0
                      ? `空フォルダ ${emptyDirCount.toLocaleString()} 個（最大 ${emptyDirs.data?.max_depth ?? 0} 階層）`
                      : '空フォルダはありません'}
            </span>
          </div>
          <p className="muted md-body-small">
            入れ子になった空フォルダを深い方からまとめて片付けます（ファイルが 1 つでも残るフォルダ、ゴミ箱、01/02/03 フォルダは保護されます）。
          </p>
        </div>

        {status.data?.error && <p className="muted analyze-note">エラー: {status.data.error}</p>}
      </article>
    </section>
  )
}
