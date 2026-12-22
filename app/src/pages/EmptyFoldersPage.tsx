import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { QueryState } from '../components/QueryState'
import { Spinner } from '../components/Spinner'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { isEmptyDirsResult } from '../types'

/** 中に何も入っていないフォルダを一覧で確かめてから、まとめて削除する画面。 */
export function EmptyFoldersPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, staleTime: 5000 })
  const rootPath = stats.data?.root_path ?? ''
  const check = useQuery({
    queryKey: ['emptyDirsCheck', rootPath],
    queryFn: () => api.emptyDirsCheck(rootPath),
    enabled: rootPath !== '',
  })
  const job = useQuery({
    queryKey: ['scanStatus'],
    queryFn: api.scanStatus,
    refetchInterval: (query) => (query.state.data?.running ? 500 : 3000),
  })

  const running = job.data?.running ?? false
  const total = check.data?.total ?? 0
  const folders = [...(check.data?.samples ?? [])].sort((a, b) => a.localeCompare(b, 'ja'))
  const result =
    !running && job.data?.kind === 'empty_dirs' && isEmptyDirsResult(job.data.result) ? job.data.result : null

  const remove = useMutation({
    mutationFn: () => api.emptyDirsRemove(rootPath),
    onSuccess: () => {
      toast.success('空フォルダの削除を開始しました', '空フォルダ')
      queryClient.invalidateQueries({ queryKey: ['scanStatus'] })
    },
    onError: (error) => toast.error(getApiErrorMessage(error), '空フォルダを削除できませんでした'),
  })

  const handleRemove = () => {
    const ok = window.confirm(
      `一覧にある空フォルダ ${total.toLocaleString()} 個を削除しますか？\n\n` +
        '写真や動画などのファイルは消えません。\n' +
        '削除したフォルダは、ゴミ箱には入りません。',
    )
    if (ok) remove.mutate()
  }

  const handleOpen = (relPath: string) => {
    api
      .openFolder(`${rootPath}\\${relPath}`)
      .catch((error) => toast.error(getApiErrorMessage(error), 'フォルダを開けませんでした'))
  }

  return (
    <section className="page wide">
      <header className="page-header">
        <h2>空フォルダ</h2>
        <p className="page-subtitle">
          中に何も入っていないフォルダを、まとめて削除します。ファイルが 1 つでもあるフォルダは残します。
        </p>
      </header>

      <div className="toolbar">
        <div className="toolbar-group">
          <span className="status-chip">
            <span className="status-dot" />
            {check.isFetching ? '確認中...' : `${total.toLocaleString()} 個`}
          </span>
          {result && (
            <span className="muted" role="status">
              {result.stopped ? '中止しました。' : ''}
              {`${result.removed.toLocaleString()} 個を削除しました`}
              {result.failed > 0 ? `（${result.failed.toLocaleString()} 個は削除できませんでした）` : ''}
            </span>
          )}
        </div>
        <div className="toolbar-group">
          <button
            type="button"
            className="button secondary"
            disabled={!rootPath || check.isFetching || running}
            onClick={() => void check.refetch()}
          >
            もう一度調べる
          </button>
          <button
            type="button"
            className="button danger"
            disabled={total === 0 || check.isFetching || running || remove.isPending}
            onClick={handleRemove}
            title={running ? 'ほかの処理が終わると削除できます' : undefined}
          >
            {remove.isPending ? <Spinner size={14} inline /> : null}
            空フォルダをまとめて削除 ({total.toLocaleString()})
          </button>
        </div>
      </div>

      <p className="muted md-body-small">
        分類を「元に戻す」ときは、必要なフォルダを自動で作り直します。Thumbs.db など、パソコンが自動で作るファイルしかないフォルダも空とみなします。
      </p>

      <QueryState
        isLoading={stats.isPending || (rootPath !== '' && check.isPending)}
        isError={stats.isError || check.isError}
        error={stats.error ?? check.error}
        isEmpty={total === 0}
        loadingMessage="空フォルダを探しています..."
        emptyMessage={rootPath ? '空フォルダはありません。' : '対象フォルダが未設定です。ホームで選んでください。'}
      />

      {folders.length > 0 && (
        <article className="card">
          {folders.map((folder) => (
            <div key={folder} className="row" style={{ justifyContent: 'space-between', flexWrap: 'nowrap' }}>
              <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{folder}</span>
              <button type="button" className="wb-btn" style={{ flexShrink: 0 }} onClick={() => handleOpen(folder)}>
                開く
              </button>
            </div>
          ))}
          {total > folders.length && (
            <p className="muted md-body-small">
              ほかに {(total - folders.length).toLocaleString()} 個あります（一覧は {folders.length.toLocaleString()} 個まで）。
            </p>
          )}
        </article>
      )}
    </section>
  )
}
