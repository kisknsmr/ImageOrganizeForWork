import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { FolderDropPanel } from '../components/FolderDropPanel'
import { QueryState } from '../components/QueryState'
import { Spinner } from '../components/Spinner'
import { type TriageAction, useTriageHistory } from '../components/triageHistoryStore'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { useDraggableFiles } from '../hooks/useDraggableFiles'
import type { FileItem } from '../types'

const ACTION_LABEL: Record<TriageAction, string> = {
  keep: 'KEEP',
  discard: 'DISCARD',
  skip: 'SKIP',
}

function formatBytes(bytes: number | undefined): string {
  if (!bytes || bytes <= 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDate(mtime: number | undefined): string {
  if (!mtime) return '—'
  const d = new Date(mtime * 1000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}/${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function TriagePage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { history, pushHistory, popHistory, registerUndoHandler } = useTriageHistory()

  const [lastId, setLastId] = useState(0)
  const [activeStamp, setActiveStamp] = useState<TriageAction | null>(null)
  const [hitKey, setHitKey] = useState<TriageAction | null>(null)
  const [zoomed, setZoomed] = useState(false)
  const [showFolderPanel, setShowFolderPanel] = useState(false)
  const stampTimerRef = useRef<number | null>(null)

  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 5000 })
  const key = useMemo(() => ['triageNext', lastId], [lastId])
  const next = useQuery({ queryKey: key, queryFn: () => api.triageNext(lastId) })
  const current: FileItem | null = next.data?.item ?? null

  const currentInfo = useQuery({
    queryKey: ['fileInfo', current?.id],
    queryFn: () => api.fileInfo(current!.id),
    enabled: current != null,
  })

  // フィルムストリップ用：未トリアージの次候補を取得し先読みする
  const upcomingParams = useMemo(() => {
    const p = new URLSearchParams()
    p.set('page', '1')
    p.set('limit', '12')
    p.set('untriaged_only', 'true')
    return p
  }, [])
  const upcoming = useQuery({
    queryKey: ['triageUpcoming', lastId],
    queryFn: () => api.files(upcomingParams),
  })
  const upcomingItems = useMemo(() => {
    const list = upcoming.data?.items ?? []
    if (!current) return list.slice(0, 10)
    return list.filter((item) => item.id !== current.id).slice(0, 10)
  }, [upcoming.data?.items, current])

  // 次3枚のプレビューをブラウザキャッシュへ先読み
  useEffect(() => {
    upcomingItems.slice(0, 3).forEach((item) => {
      const img = new Image()
      img.src = api.previewUrl(item.id)
    })
  }, [upcomingItems])

  useEffect(() => {
    return () => {
      if (stampTimerRef.current) window.clearTimeout(stampTimerRef.current)
    }
  }, [])

  const folders = useQuery({
    queryKey: ['folders'],
    queryFn: api.folders,
    enabled: showFolderPanel,
  })

  const discarded = useQuery({
    queryKey: ['files', 'discard'],
    queryFn: () => api.filesByTriage('discard'),
  })
  const discardedTotal = discarded.data?.total ?? 0
  const discardedItems = discarded.data?.items ?? []
  const remainingTotal = upcoming.data?.total ?? 0
  const totalCount = stats.data?.total ?? 0
  const triagedCount = stats.data?.triaged ?? 0

  const trashDiscardedMutation = useMutation({
    mutationFn: (ids: number[]) => api.batchMoveToTrash(ids),
    onSuccess: async (res) => {
      const failed = res.failed_ids?.length ?? 0
      if (failed > 0) {
        toast.warning(`ゴミ箱へ: ${res.moved} 件 / 失敗: ${failed} 件`, 'Triage')
      } else {
        toast.success(`Discard した ${res.moved} 件をゴミ箱へ送りました`, 'Triage')
      }
      await discarded.refetch()
      queryClient.invalidateQueries({ queryKey: ['stats'] })
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), 'ゴミ箱移動に失敗しました')
    },
  })

  const trashDiscarded = () => {
    if (!discardedItems.length || trashDiscardedMutation.isPending) return
    const message =
      `Discard 判定した ${discardedItems.length} 件をゴミ箱へ移動します。` +
      (discardedTotal > discardedItems.length
        ? `\n（全 ${discardedTotal} 件のうち先頭 ${discardedItems.length} 件。残りは再実行してください）`
        : '') +
      '\nよろしいですか？'
    if (!window.confirm(message)) return
    trashDiscardedMutation.mutate(discardedItems.map((item) => item.id))
  }

  const triageMutation = useMutation({
    mutationFn: ({ id, action }: { id: number; action: TriageAction | null }) => api.triage(id, action),
    onError: (error) => {
      toast.error(getApiErrorMessage(error), 'トリアージに失敗しました')
    },
  })

  const moveMutation = useMutation({
    mutationFn: ({ ids, folder }: { ids: number[]; folder: string }) => api.batchMoveFile(ids, folder),
    onSuccess: (res, vars) => {
      const folderLabel = vars.folder.split(/[\\/]/).pop() || vars.folder
      if ((res.failed_ids?.length ?? 0) > 0) {
        toast.warning(`移動失敗: ${res.failed_ids.length} 件`, 'Triage')
      } else {
        toast.success(`「${folderLabel}」へ移動しました`, 'Triage')
      }
      if (current) setLastId(current.id)
      queryClient.invalidateQueries({ queryKey: ['stats'] })
      queryClient.invalidateQueries({ queryKey: ['triageUpcoming'] })
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '移動に失敗しました')
    },
  })

  const apply = useCallback(
    async (action: TriageAction) => {
      if (!current || triageMutation.isPending) return
      const target = current
      setZoomed(false)
      setActiveStamp(action)
      setHitKey(action)
      if (stampTimerRef.current) window.clearTimeout(stampTimerRef.current)
      stampTimerRef.current = window.setTimeout(() => {
        setActiveStamp(null)
        setHitKey(null)
      }, 220)
      try {
        await triageMutation.mutateAsync({ id: target.id, action })
        pushHistory({
          id: target.id,
          filename: target.filename,
          action,
          prev: target.triage_status,
        })
        setLastId(target.id)
        queryClient.invalidateQueries({ queryKey: ['stats'] })
        queryClient.invalidateQueries({ queryKey: ['files', 'discard'] })
        queryClient.invalidateQueries({ queryKey: ['triageUpcoming'] })
      } catch {
        // handled by onError
      }
    },
    [current, pushHistory, queryClient, triageMutation],
  )

  const undo = useCallback(async () => {
    if (triageMutation.isPending) return
    const item = history[0]
    if (!item) {
      toast.info('戻せる履歴はありません')
      return
    }
    try {
      await triageMutation.mutateAsync({ id: item.id, action: null })
      popHistory()
      setZoomed(false)
      setLastId(Math.max(0, item.id - 1))
      toast.success(`${item.filename} の判定を取り消しました`, 'Undo')
      queryClient.invalidateQueries({ queryKey: ['stats'] })
      queryClient.invalidateQueries({ queryKey: ['files', 'discard'] })
      queryClient.invalidateQueries({ queryKey: ['triageUpcoming'] })
    } catch {
      // handled by onError
    }
  }, [history, popHistory, queryClient, toast, triageMutation])

  useEffect(() => {
    registerUndoHandler(() => {
      void undo()
    })
    return () => registerUndoHandler(null)
  }, [registerUndoHandler, undo])

  const handleDropToFolder = (folder: string, ids: number[]) => {
    moveMutation.mutate({ ids, folder })
  }

  const handleFolderCreated = () => {
    queryClient.invalidateQueries({ queryKey: ['folders'] })
  }

  const onDragStart = useDraggableFiles(current ? [current.id] : [])

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      const target = ev.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return
      if (ev.code === 'Space' && !ev.repeat) {
        ev.preventDefault()
        setZoomed(true)
        return
      }
      if (ev.key === 'ArrowRight' || ev.key.toLowerCase() === 'd') void apply('keep')
      if (ev.key === 'ArrowLeft' || ev.key.toLowerCase() === 'a') void apply('discard')
      if (ev.key === 'ArrowDown' || ev.key.toLowerCase() === 's') void apply('skip')
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
        ev.preventDefault()
        void undo()
      }
    }
    const onKeyUp = (ev: KeyboardEvent) => {
      if (ev.code === 'Space') setZoomed(false)
    }
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('keyup', onKeyUp)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('keyup', onKeyUp)
    }
  }, [apply, undo])

  const busy = triageMutation.isPending || moveMutation.isPending
  const dimensions =
    currentInfo.data?.width && currentInfo.data?.height
      ? `${currentInfo.data.width} × ${currentInfo.data.height}`
      : null

  return (
    <section className="page wide triage-page">
      <div className={showFolderPanel ? 'triage-layout' : 'triage-single'}>
        <div className="triage-main">
          <article className="triage-stage">
            <QueryState
              isLoading={next.isPending}
              isError={next.isError}
              error={next.error}
              isEmpty={false}
              loadingMessage="ライトテーブルへ次の画像を読み込み中..."
            />

            {!next.isPending && !next.isError && !current && (
              <div className="state-card triage-empty">
                <div className="triage-empty-body">
                  <p className="section-title">
                    {totalCount === 0
                      ? 'まだライブラリが読み込まれていません'
                      : '未判定の写真はすべて完了しました'}
                  </p>
                  <p className="muted">
                    {totalCount === 0
                      ? '「分ける」→「ライブラリ取込・解析」から対象フォルダをスキャンしてください。'
                      : 'ギャラリーや掃除タブで最終確認・ゴミ箱整理を進められます。'}
                  </p>
                  <div className="row" style={{ justifyContent: 'center', marginTop: 8 }}>
                    {totalCount === 0 ? (
                      <Link to="/import" className="button">
                        フォルダを取り込む
                      </Link>
                    ) : (
                      <Link to="/gallery" className="button secondary">
                        ギャラリーを見る
                      </Link>
                    )}
                  </div>
                </div>
              </div>
            )}

            {current ? (
              <>
                <header className="stage-head">
                  <div className="stage-head-info">
                    <div className="stage-head-fname">{current.filename}</div>
                    <div className="stage-head-path" title={current.path}>
                      {current.path}
                    </div>
                  </div>
                  <div className="stage-head-spacer" />
                  {typeof current.quality_score === 'number' && (
                    <span className="status-chip">
                      品質 <b>{current.quality_score.toFixed(2)}</b>
                    </span>
                  )}
                  {typeof current.blur_score === 'number' && (
                    <span className="status-chip">
                      ぼけ <b>{Math.round(current.blur_score)}</b>
                    </span>
                  )}
                  <span className="stage-counter">
                    <b>{(triagedCount + 1).toLocaleString()}</b> 枚目 / 残り{' '}
                    <span>{remainingTotal.toLocaleString()}</span>
                  </span>
                </header>

                <div className={`light-table ${zoomed ? 'is-zoomed' : ''}`}>
                  <div className="light-table-glow" aria-hidden="true" />
                  <div className="photo-frame">
                    <img
                      className={`triage-image ${zoomed ? 'zoomed' : ''}`}
                      src={api.previewUrl(current.id)}
                      alt={current.filename}
                      draggable={!zoomed}
                      onDragStart={onDragStart(current.id)}
                      onDoubleClick={() => setZoomed((z) => !z)}
                      title="ダブルクリックまたは Space 長押しで拡大 / フォルダパネルへドラッグ移動可"
                    />
                    {activeStamp && (
                      <span className={`triage-stamp ${activeStamp}`}>
                        {ACTION_LABEL[activeStamp]}
                      </span>
                    )}
                  </div>
                </div>

                <div className="photo-meta">
                  <span>
                    更新 <b>{formatDate(currentInfo.data?.mtime ?? current.mtime)}</b>
                  </span>
                  <span>
                    サイズ <b>{formatBytes(currentInfo.data?.size ?? current.size)}</b>
                    {dimensions ? ` · ${dimensions}` : ''}
                  </span>
                  <span>
                    形式 <b>{(current.extension || current.content_type || '—').toUpperCase()}</b>
                  </span>
                  <span>Space 長押し / ダブルクリックで拡大確認</span>
                </div>
              </>
            ) : null}
          </article>

          {upcomingItems.length > 0 && (
            <div className="film-wrap">
              <div className="film-label">
                <span>次の写真 — フィルムストリップ</span>
                <span>クリックで先頭へ移動 · 次の {Math.min(3, upcomingItems.length)} 枚を先読み中</span>
              </div>
              <div className="film">
                <div className="film-frames">
                  {upcomingItems.map((item, idx) => (
                    <button
                      key={item.id}
                      type="button"
                      className={`film-frame ${idx === 0 ? 'next' : ''}`}
                      title={`${item.filename} を今すぐ表示`}
                      onClick={() => {
                        setZoomed(false)
                        setLastId(Math.max(0, item.id - 1))
                      }}
                    >
                      <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                      {idx === 0 && <span className="next-tag">NEXT</span>}
                      <span className="frame-no">#{String(idx + 1).padStart(2, '0')}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {current && (
            <div className="keybar" role="group" aria-label="判定キー">
              <button
                type="button"
                className={`key-pad key-discard ${hitKey === 'discard' ? 'hit' : ''}`}
                onClick={() => void apply('discard')}
                disabled={busy}
              >
                <span className="key-cap">A</span>
                <span>DISCARD</span>
                <small>捨てる候補 · ← キー</small>
              </button>
              <button
                type="button"
                className={`key-pad key-skip ${hitKey === 'skip' ? 'hit' : ''}`}
                onClick={() => void apply('skip')}
                disabled={busy}
              >
                <span className="key-cap">S</span>
                <span>SKIP</span>
                <small>あとで · ↓ キー</small>
              </button>
              <button
                type="button"
                className={`key-pad key-keep ${hitKey === 'keep' ? 'hit' : ''}`}
                onClick={() => void apply('keep')}
                disabled={busy}
              >
                <span className="key-cap">D</span>
                <span>KEEP</span>
                <small>残す · → キー</small>
              </button>
            </div>
          )}

          <div className="triage-foot">
            <button
              className="button secondary"
              type="button"
              onClick={() => void undo()}
              disabled={busy || !history.length}
            >
              {busy ? <Spinner size={14} inline /> : null}
              戻す（Ctrl+Z）
            </button>
            <button
              className="button danger"
              type="button"
              onClick={trashDiscarded}
              disabled={busy || trashDiscardedMutation.isPending || !discardedTotal}
              title="Discard 判定したファイルをまとめてゴミ箱へ移動します"
            >
              {trashDiscardedMutation.isPending ? <Spinner size={14} inline /> : null}
              Discard {discardedTotal.toLocaleString()}枚をゴミ箱へ移動
            </button>
            <button
              className={`button ghost ${showFolderPanel ? 'active' : ''}`}
              type="button"
              onClick={() => setShowFolderPanel((v) => !v)}
              title="右側にフォルダツリーを表示し、ドラッグ移動できるようにします"
            >
              {showFolderPanel ? 'フォルダ移動パネルを閉じる' : 'フォルダへ移動...'}
            </button>
            <span className="triage-hint">
              <kbd>A</kbd> Discard / <kbd>S</kbd> Skip / <kbd>D</kbd> Keep — 押した瞬間に次へ進みます。間違えたら{' '}
              <kbd>Ctrl+Z</kbd>。
            </span>
          </div>
        </div>

        {showFolderPanel && (
          <FolderDropPanel
            folders={folders.data?.folders ?? []}
            libraryRoot={folders.data?.root_path}
            counts={folders.data?.counts}
            onDropFiles={handleDropToFolder}
            onFolderCreated={handleFolderCreated}
            rootPath={
              current?.path
                ? current.path.substring(
                    0,
                    current.path.lastIndexOf(current.path.includes('\\') ? '\\' : '/'),
                  )
                : undefined
            }
            disabled={busy}
          />
        )}
      </div>
    </section>
  )
}
