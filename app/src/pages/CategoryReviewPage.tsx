import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { Pager } from '../components/Pager'
import { PaneResizer } from '../components/PaneResizer'
import { PreviewPane } from '../components/PreviewPane'
import { QueryState } from '../components/QueryState'
import { ResizableLayout } from '../components/ResizableLayout'
import { SelectAllButton } from '../components/SelectAllButton'
import { Spinner } from '../components/Spinner'
import { Thumb } from '../components/Thumb'
import { ViewMenu } from '../components/ViewMenu'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { useFitPageSize } from '../hooks/useFitPageSize'
import { usePageSize } from '../hooks/usePageSize'
import { useRangeSelect, withShift } from '../hooks/useRangeSelect'
import { useResizablePane } from '../hooks/useResizablePane'
import { useViewMode } from '../hooks/useViewMode'
import type {
  AiReviewCancelResult,
  AiReviewFileItem,
  AiReviewFolderKind,
  PreviewTarget,
} from '../types'
import { shortFolder } from '../utils/format'

type KindFilter = 'all' | AiReviewFolderKind

const KIND_LABELS: Record<AiReviewFolderKind, string> = {
  category: 'カテゴリー',
  mine: '自分で作成',
  event: 'イベント',
  people: '人物',
}

const KIND_FILTER_CHIPS: Array<{ id: KindFilter; label: string }> = [
  { id: 'all', label: 'すべて' },
  { id: 'category', label: 'カテゴリー' },
  { id: 'mine', label: '自分で作成' },
  { id: 'event', label: 'イベント' },
  { id: 'people', label: '人物' },
]

function summarizeCancelResult(res: AiReviewCancelResult): string {
  const parts: string[] = []
  if (res.restored > 0) parts.push(`元のフォルダへ復元 ${res.restored.toLocaleString()} 枚`)
  if (res.unlinked > 0) parts.push(`リンク解除 ${res.unlinked.toLocaleString()} 枚（原本保持）`)
  if (res.moved_fallback > 0) parts.push(`ライブラリ直下へ戻し ${res.moved_fallback.toLocaleString()} 枚`)
  if (res.removed_dirs > 0) parts.push(`空フォルダ ${res.removed_dirs} 個削除`)
  return parts.length > 0 ? parts.join(' · ') : '対象はありませんでした'
}

/**
 * 独立した「分類確認ビュー」。
 * AI で仕分けた各カテゴリー／イベント／人物フォルダの中身を目視チェックし、
 * 想定と違う写真だけを 1 枚ずつ、または複数選択／カテゴリー単位で元の場所へ戻せる。
 */
export function CategoryReviewPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const view = useViewMode('ai-review')
  const pane = useResizablePane('ai-review')
  const fitPageSize = useFitPageSize(view.mode, view.size, (pane.width ?? 340) + 250)
  const { pageSize, setting: pageSizeSetting, setPageSize } = usePageSize('ai-review', fitPageSize)

  const [kindFilter, setKindFilter] = useState<KindFilter>('all')
  const [selectedFolderPath, setSelectedFolderPath] = useState<string>('')
  const [search, setSearch] = useState('')
  const [includeVideos, setIncludeVideos] = useState(false)
  const [page, setPage] = useState(1)
  const [checkedIds, setCheckedIds] = useState<number[]>([])
  const [previewId, setPreviewId] = useState<number | null>(null)
  const [moveTargetFolder, setMoveTargetFolder] = useState<string>('')
  const [singleMoveTarget, setSingleMoveTarget] = useState<string>('')

  const foldersQuery = useQuery({
    queryKey: ['ai-review-folders', includeVideos],
    queryFn: () => api.aiReviewFolders(includeVideos),
    refetchInterval: 10000,
  })

  const allFolders = useMemo(() => foldersQuery.data?.folders ?? [], [foldersQuery.data])
  const filteredFolders = useMemo(
    () => (kindFilter === 'all' ? allFolders : allFolders.filter((f) => f.kind === kindFilter)),
    [allFolders, kindFilter],
  )

  const activeFolder = useMemo(() => {
    if (selectedFolderPath) {
      const hit = filteredFolders.find(
        (f) => f.path.toLowerCase() === selectedFolderPath.toLowerCase(),
      )
      if (hit) return hit
    }
    return filteredFolders[0] ?? null
  }, [filteredFolders, selectedFolderPath])

  const activeFolderPath = activeFolder?.path ?? ''

  const otherFolders = useMemo(
    () => allFolders.filter((f) => f.path.toLowerCase() !== activeFolderPath.toLowerCase()),
    [allFolders, activeFolderPath],
  )

  const effectiveMoveTarget = useMemo(() => {
    if (moveTargetFolder && otherFolders.some((f) => f.path === moveTargetFolder)) {
      return moveTargetFolder
    }
    return otherFolders[0]?.path ?? ''
  }, [moveTargetFolder, otherFolders])

  const effectiveSingleMoveTarget = useMemo(() => {
    if (singleMoveTarget && otherFolders.some((f) => f.path === singleMoveTarget)) {
      return singleMoveTarget
    }
    return otherFolders[0]?.path ?? ''
  }, [singleMoveTarget, otherFolders])

  const filesQuery = useQuery({
    queryKey: ['ai-review-files', activeFolderPath, page, pageSize, search.trim(), includeVideos],
    queryFn: () =>
      api.aiReviewFiles({
        folderPath: activeFolderPath,
        page,
        limit: pageSize,
        search: search.trim(),
        includeVideos,
      }),
    enabled: activeFolderPath.length > 0,
    placeholderData: keepPreviousData,
  })

  const items = useMemo(() => filesQuery.data?.items ?? [], [filesQuery.data?.items])
  const totalItems = filesQuery.data?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize))
  const safePage = Math.min(page, totalPages)

  const activeItem: AiReviewFileItem | null = useMemo(() => {
    if (items.length === 0) return null
    if (previewId != null) {
      const found = items.find((it) => it.id === previewId)
      if (found) return found
    }
    return items[0]
  }, [items, previewId])

  const activeIndex = useMemo(() => {
    if (!activeItem) return -1
    return items.findIndex((it) => it.id === activeItem.id)
  }, [items, activeItem])

  const validCheckedIds = useMemo(() => {
    const idSet = new Set(items.map((it) => it.id))
    return checkedIds.filter((id) => idSet.has(id))
  }, [checkedIds, items])

  const refreshAll = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ['ai-review-folders'] })
    queryClient.invalidateQueries({ queryKey: ['ai-review-files'] })
    queryClient.invalidateQueries({ queryKey: ['ai-capabilities'] })
    queryClient.invalidateQueries({ queryKey: ['cross-folders'] })
    queryClient.invalidateQueries({ queryKey: ['stats'] })
    queryClient.invalidateQueries({ queryKey: ['folders'] })
  }, [queryClient])

  const cancelFilesMutation = useMutation({
    mutationFn: (fileIds: number[]) => api.aiReviewCancelFiles(fileIds),
    onSuccess: (res, fileIds) => {
      const removedSet = new Set(fileIds)
      // プレビューしていた写真がキャンセルされたら自動的に次の写真へ進める
      if (activeItem && removedSet.has(activeItem.id)) {
        const remaining = items.filter((it) => !removedSet.has(it.id))
        const nextItem =
          remaining[Math.min(Math.max(activeIndex, 0), Math.max(0, remaining.length - 1))] ?? null
        setPreviewId(nextItem?.id ?? null)
      }
      setCheckedIds((prev) => prev.filter((id) => !removedSet.has(id)))

      const msg = summarizeCancelResult(res)
      if (res.failed_ids.length > 0) {
        toast.warning(`${msg}（失敗 ${res.failed_ids.length} 枚）`)
      } else {
        toast.success(msg, '元の場所へ戻しました')
      }
      refreshAll()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '元の場所へ戻せませんでした'),
  })

  const cancelFolderMutation = useMutation({
    mutationFn: (folderPath: string) => api.aiReviewCancelFolder(folderPath),
    onSuccess: (res) => {
      setCheckedIds([])
      setPreviewId(null)
      setPage(1)
      const msg = summarizeCancelResult(res)
      if (res.failed_ids.length > 0) {
        toast.warning(`${msg}（失敗 ${res.failed_ids.length} 枚）`)
      } else {
        toast.success(msg, '分類を元に戻しました')
      }
      refreshAll()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '分類を元に戻せませんでした'),
  })

  const moveMutation = useMutation({
    mutationFn: ({ ids, folder }: { ids: number[]; folder: string }) =>
      api.batchMoveFile(ids, folder),
    onSuccess: (res, vars) => {
      const movedSet = new Set(vars.ids)
      if (activeItem && movedSet.has(activeItem.id)) {
        const remaining = items.filter((it) => !movedSet.has(it.id))
        const nextItem =
          remaining[Math.min(Math.max(activeIndex, 0), Math.max(0, remaining.length - 1))] ?? null
        setPreviewId(nextItem?.id ?? null)
      }
      setCheckedIds((prev) => prev.filter((id) => !movedSet.has(id)))
      const label = vars.folder.split(/[\\/]/).pop() || vars.folder
      if (res.failed_ids.length > 0) {
        toast.warning(`「${label}」へ ${res.moved} 枚を移しました（失敗 ${res.failed_ids.length} 枚）`)
      } else {
        toast.success(`${res.moved} 枚を「${label}」へ移しました`)
      }
      refreshAll()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '別の分類へ移せませんでした'),
  })

  const busy =
    cancelFilesMutation.isPending || cancelFolderMutation.isPending || moveMutation.isPending

  const goPrev = useCallback(() => {
    if (activeIndex > 0) setPreviewId(items[activeIndex - 1].id)
  }, [activeIndex, items])

  const goNext = useCallback(() => {
    if (activeIndex >= 0 && activeIndex < items.length - 1) setPreviewId(items[activeIndex + 1].id)
  }, [activeIndex, items])

  // キーボード操作: ←/→ で写真切替、U で表示中の 1 枚を即キャンセル
  useEffect(() => {
    if (!activeItem) return
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return
      }
      if (e.key === 'ArrowLeft') {
        e.preventDefault()
        goPrev()
      } else if (e.key === 'ArrowRight') {
        e.preventDefault()
        goNext()
      } else if ((e.key === 'u' || e.key === 'U') && !busy && !e.ctrlKey && !e.metaKey) {
        e.preventDefault()
        cancelFilesMutation.mutate([activeItem.id])
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [activeItem, busy, goPrev, goNext, cancelFilesMutation])

  const range = useRangeSelect(
    items.map((it) => it.id),
    validCheckedIds,
    setCheckedIds,
  )
  /** ふつうに押すと大きく見る。Ctrl は 1 枚ずつ、Shift は前に押した写真からまとめて選ぶ */
  const press = (id: number, e: { ctrlKey: boolean; metaKey: boolean; shiftKey: boolean }) => {
    if ((e.ctrlKey || e.metaKey || e.shiftKey) && !busy) {
      range.pick(id, e.shiftKey)
    } else {
      range.startFrom(id)
      setPreviewId(id)
    }
  }

  const handleCancelFolder = () => {
    if (!activeFolder) return
    const ok = window.confirm(
      `「${activeFolder.display_name}」（${activeFolder.file_count.toLocaleString()} 枚）の写真を全部、元の場所へ戻します。\n` +
        `・移動した写真は元のフォルダへ戻ります\n` +
        `・リンクは外すだけで、元の写真は残ります\n` +
        `・他のカテゴリーフォルダには影響しません\n\n実行しますか？`,
    )
    if (!ok) return
    cancelFolderMutation.mutate(activeFolder.path)
  }

  const handleOpenFolder = (path: string) => {
    api
      .openFolder(path)
      .catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  const previewTarget: PreviewTarget | null = useMemo(() => {
    if (!activeItem || !activeFolder) return null
    return {
      id: activeItem.id,
      filename: activeItem.filename,
      path: activeItem.path,
      size: activeItem.size,
      mtime: activeItem.mtime,
      extension: activeItem.extension,
      content_type: activeItem.content_type,
      triage_status: activeItem.triage_status,
      blur_score: activeItem.blur_score,
      contextLabel: activeFolder.display_name,
      contextBadge: activeItem.is_link ? 'リンク' : KIND_LABELS[activeFolder.kind],
    }
  }, [activeItem, activeFolder])

  const kindCounts = useMemo(() => {
    const counts: Record<KindFilter, number> = {
      all: allFolders.length,
      category: 0,
      mine: 0,
      event: 0,
      people: 0,
    }
    for (const f of allFolders) {
      counts[f.kind] += 1
    }
    return counts
  }, [allFolders])

  return (
    <section className="page wide review-page">
      <header className="page-header ai-header-row">
        <div>
          <h2>分類確認</h2>
          <p className="page-subtitle">
            AI が分けたフォルダを見直し、違う写真だけを元の場所へ戻せます。
          </p>
        </div>
        <div className="row">
          <label className={`ctrl-toggle-chip ${includeVideos ? 'active' : ''}`}>
            <input
              type="checkbox"
              checked={includeVideos}
              onChange={(e) => {
                setIncludeVideos(e.target.checked)
                setPage(1)
              }}
            />
            <span>動画も含める</span>
          </label>
          <button
            type="button"
            className="button secondary"
            disabled={foldersQuery.isFetching || filesQuery.isFetching}
            onClick={refreshAll}
          >
            再読込
          </button>
          <Link to="/ai-organize" className="button ghost">
            自動分類（AI）へ
          </Link>
        </div>
      </header>

      <QueryState
        isLoading={foldersQuery.isPending}
        isError={foldersQuery.isError}
        error={foldersQuery.error}
        isEmpty={false}
        loadingMessage="分類済みフォルダを読み込み中..."
      />

      {!foldersQuery.isPending && !foldersQuery.isError && allFolders.length === 0 && (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">確認できる分類済みフォルダがまだありません</p>
            <p className="muted">
              先に「自動分類（AI）」でカテゴリー仕分けやイベントまとめを実行すると、ここに分類済みフォルダが一覧表示され、写真ごとにキャンセルや再配置ができます。
            </p>
            <Link to="/ai-organize" className="button">
              自動分類（AI）を開く
            </Link>
          </div>
        </div>
      )}

      {!foldersQuery.isPending && !foldersQuery.isError && allFolders.length > 0 && (
        <ResizableLayout className="workspace review-workspace" pane={pane}>
          {/* 左ペイン: 分類済みフォルダ一覧 */}
          <aside className="pane review-folder-pane" aria-label="分類済みフォルダ一覧">
            <div className="pane-header">
              <h3 className="section-title">分類済みフォルダ</h3>
              <span className="pane-count">{filteredFolders.length} 件</span>
            </div>

            <div className="review-kind-chips" role="group" aria-label="分類種別で絞り込み">
              {KIND_FILTER_CHIPS.map((chip) => (
                <button
                  key={chip.id}
                  type="button"
                  className={`fchip review-kind-chip ${kindFilter === chip.id ? 'active' : ''}`}
                  onClick={() => {
                    setKindFilter(chip.id)
                    setPage(1)
                    setCheckedIds([])
                    setPreviewId(null)
                  }}
                >
                  {chip.label}
                  <span className="review-kind-num">{kindCounts[chip.id]}</span>
                </button>
              ))}
            </div>

            <div className="pane-body">
              {filteredFolders.length === 0 ? (
                <p className="muted" style={{ padding: '12px 6px', fontSize: '0.84rem' }}>
                  この種別のフォルダはありません。
                </p>
              ) : (
                <div className="group-list">
                  {filteredFolders.map((folder) => {
                    const isSelected = activeFolderPath.toLowerCase() === folder.path.toLowerCase()
                    return (
                      <button
                        key={folder.path}
                        type="button"
                        className={`group-item review-folder-item ${isSelected ? 'selected' : ''}`}
                        onClick={() => {
                          setSelectedFolderPath(folder.path)
                          setPage(1)
                          setCheckedIds([])
                          setPreviewId(null)
                        }}
                        title={folder.path}
                      >
                        <div className="review-folder-head">
                          <span className={`review-kind-badge kind-${folder.kind}`}>
                            {KIND_LABELS[folder.kind]}
                          </span>
                          <span className="group-item-title">{folder.display_name}</span>
                        </div>
                        <span className="group-item-meta">
                          {folder.file_count.toLocaleString()} 枚
                          {folder.undoable_count > 0
                            ? ` · 履歴 ${folder.undoable_count.toLocaleString()}`
                            : ''}
                          {folder.link_count > 0 ? ` · リンク ${folder.link_count}` : ''}
                        </span>
                      </button>
                    )
                  })}
                </div>
              )}
            </div>
          </aside>

          {/* 中央ペイン: コントロールデッキ ＋ サムネイル一覧 */}
          <div className="review-main-col">
            {activeFolder && (
              <div className="card ctrl-deck review-deck">
                {/* ① 絞り込み・表示設定 */}
                <div className="ctrl-section">
                  <div className="ctrl-section-head">
                    <div className="ctrl-section-title-group">
                      <span className={`review-kind-badge kind-${activeFolder.kind}`}>
                        {KIND_LABELS[activeFolder.kind]}
                      </span>
                      <h3 className="ctrl-section-title">{activeFolder.display_name}</h3>
                      <span className="muted" style={{ fontSize: '0.82rem', fontVariantNumeric: 'tabular-nums' }}>
                        {totalItems.toLocaleString()} 枚
                      </span>
                    </div>
                    <div className="ctrl-section-tools">
                      <Link
                        to={`/bulk-move?folder=${encodeURIComponent(activeFolder.path)}`}
                        className="button secondary"
                        title="このフォルダの写真を、日ごとに選んで別のフォルダへ一気に移します"
                      >
                        まとめて移す
                      </Link>
                      <button
                        type="button"
                        className="button ghost"
                        onClick={() => handleOpenFolder(activeFolder.path)}
                        title={activeFolder.path}
                      >
                        フォルダを開く
                      </button>
                      <button
                        type="button"
                        className="button danger-outline"
                        disabled={busy || totalItems === 0}
                        onClick={handleCancelFolder}
                        title="このカテゴリーフォルダ内の写真だけをすべて元の場所へ戻します"
                      >
                        {cancelFolderMutation.isPending ? <Spinner size={14} inline /> : null}
                        全部戻す
                      </button>
                    </div>
                  </div>

                  <div className="review-filter-bar">
                    <input
                      type="search"
                      className="input review-search-input"
                      placeholder="ファイル名・元のフォルダで探す"
                      value={search}
                      onChange={(e) => {
                        setSearch(e.target.value)
                        setPage(1)
                      }}
                      aria-label="分類内の写真を検索"
                    />
                    <div className="review-view-controls">
                      <ViewMenu
                        view={view}
                        pageSize={{
                          setting: pageSizeSetting,
                          resolved: fitPageSize,
                          onChange: (size) => {
                            setPageSize(size)
                            setPage(1)
                          },
                        }}
                      />
                      <Pager page={safePage} totalPages={totalPages} onChange={setPage} />
                    </div>
                  </div>
                </div>

                {/* ② 選択写真の一括キャンセル・別分類へ移動 */}
                <div className="ctrl-action-bar">
                  <div className="ctrl-exec-row">
                    <SelectAllButton
                      selected={validCheckedIds.length}
                      onSelectAll={() => setCheckedIds(items.map((it) => it.id))}
                      onClear={() => setCheckedIds([])}
                      disabled={busy || items.length === 0}
                    />

                    <div className="review-bulk-actions">
                      {otherFolders.length > 0 && (
                        <div className="review-move-group">
                          <select
                            className="input review-move-select"
                            value={effectiveMoveTarget}
                            disabled={busy || validCheckedIds.length === 0}
                            onChange={(e) => setMoveTargetFolder(e.target.value)}
                            aria-label="移動先の分類フォルダ"
                          >
                            {otherFolders.map((f) => (
                              <option key={f.path} value={f.path}>
                                [{KIND_LABELS[f.kind]}] {f.display_name}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            className="button secondary"
                            disabled={busy || validCheckedIds.length === 0 || !effectiveMoveTarget}
                            onClick={() =>
                              moveMutation.mutate({
                                ids: validCheckedIds,
                                folder: effectiveMoveTarget,
                              })
                            }
                          >
                            移す
                          </button>
                        </div>
                      )}

                      <button
                        type="button"
                        className="button btn-count"
                        disabled={busy || validCheckedIds.length === 0}
                        onClick={() => cancelFilesMutation.mutate(validCheckedIds)}
                      >
                        {cancelFilesMutation.isPending ? <Spinner size={14} inline /> : null}
                        {validCheckedIds.length} 枚を戻す
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            )}

            <QueryState
              isLoading={filesQuery.isPending && !filesQuery.data}
              isError={filesQuery.isError}
              error={filesQuery.error}
              isEmpty={!filesQuery.isPending && !filesQuery.isError && items.length === 0}
              loadingMessage="分類フォルダ内の写真を読み込み中..."
              emptyMessage={
                search.trim()
                  ? '検索条件に一致する写真がありません。'
                  : 'このフォルダに写真はありません。'
              }
            />

            {items.length > 0 && (
              <div
                className={view.mode === 'grid' ? 'thumb-grid' : 'thumb-list'}
                style={
                  view.mode === 'grid'
                    ? ({ ['--thumb-size' as string]: `${view.size}px` } as React.CSSProperties)
                    : undefined
                }
              >
                {items.map((item) => {
                  const isChecked = validCheckedIds.includes(item.id)
                  const isPreviewing = activeItem?.id === item.id
                  const origShort = shortFolder(item.original_folder ?? '')
                  return (
                    <div
                      key={item.id}
                      role="button"
                      tabIndex={0}
                      className={`thumb-item review-card ${isChecked ? 'selected' : ''} ${isPreviewing ? 'is-previewing' : ''}`}
                      onClick={(e) => press(item.id, e)}
                      onKeyDown={(e) => {
                        if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) {
                          e.preventDefault()
                          press(item.id, e)
                        }
                      }}
                    >
                      <div className="thumb-media">
                        <label
                          className="review-card-check"
                          onClick={(e) => e.stopPropagation()}
                          title="複数選択"
                        >
                          <input
                            type="checkbox"
                            checked={isChecked}
                            disabled={busy}
                            onChange={(e) => range.pick(item.id, withShift(e))}
                          />
                        </label>
                        {item.is_link && (
                          <span className="review-link-pill" title="元の写真とは別に作ったリンクです（外しても元の写真は残ります）">
                            リンク
                          </span>
                        )}
                        <Thumb id={item.id} alt={item.filename} compact={view.mode === 'list'} />
                        <button
                          type="button"
                          className="review-quick-undo"
                          disabled={busy}
                          title={
                            item.is_link
                              ? 'リンクを外す（原本は残す）'
                              : item.original_folder
                                ? `「${item.original_folder}」へ戻す`
                                : '対象フォルダの直下へ戻す（元の場所の記録がありません）'
                          }
                          aria-label={`${item.filename} を元の場所へ戻す`}
                          onClick={(e) => {
                            e.stopPropagation()
                            cancelFilesMutation.mutate([item.id])
                          }}
                        >
                          ↩ 戻す
                        </button>
                      </div>
                      <span title={item.filename}>{item.filename}</span>
                      <p className="thumb-meta" title={item.original_folder ?? item.path}>
                        {item.is_link
                          ? `リンク · 原本: ${origShort || '保持'}`
                          : origShort
                            ? `元: ${origShort}`
                            : '履歴なし（直下へ戻し可）'}
                      </p>
                    </div>
                  )
                })}
              </div>
            )}
          </div>

          <PaneResizer
            onPointerDown={pane.onPointerDown}
            onKeyDown={pane.onKeyDown}
            onReset={pane.reset}
            isResizing={pane.isResizing}
          />

          {/* 右ペイン: 大きめプレビュー ＋ 1 クリック分類キャンセル＆別カテゴリー移動 */}
          <PreviewPane
            item={previewTarget}
            groupTitle={activeFolder?.display_name}
            positionLabel={
              items.length > 0 && activeIndex >= 0
                ? `${activeIndex + 1} / ${items.length}`
                : undefined
            }
            onPrev={items.length > 1 ? goPrev : undefined}
            onNext={items.length > 1 ? goNext : undefined}
            canPrev={activeIndex > 0}
            canNext={activeIndex >= 0 && activeIndex < items.length - 1}
            emptyMessage="写真を押すと、ここに大きく出ます。"
            extraAction={
              activeItem ? (
                <div className="review-preview-action">
                  <div className="review-origin-box">
                    <span className="kpi-label">
                      {activeItem.is_link ? 'リンク元（原本）' : '元の場所'}
                    </span>
                    <p
                      className="mono review-origin-path"
                      title={activeItem.original_path ?? foldersQuery.data?.root_path ?? ''}
                    >
                      {activeItem.original_folder
                        ? activeItem.original_folder
                        : foldersQuery.data?.root_path
                          ? `${foldersQuery.data.root_path}（履歴なしのため直下）`
                          : '不明'}
                    </p>
                  </div>

                  <button
                    type="button"
                    className="button danger review-cancel-single-btn"
                    disabled={busy}
                    onClick={() => cancelFilesMutation.mutate([activeItem.id])}
                  >
                    {cancelFilesMutation.isPending ? <Spinner size={14} inline /> : null}
                    {activeItem.is_link
                      ? 'リンクを外す（原本は残す）'
                      : '元の場所へ戻す'}
                  </button>

                  {otherFolders.length > 0 && !activeItem.is_link && (
                    <div className="review-single-move">
                      <select
                        className="input"
                        value={effectiveSingleMoveTarget}
                        disabled={busy}
                        onChange={(e) => setSingleMoveTarget(e.target.value)}
                        aria-label="この写真を移動する別の分類"
                      >
                        {otherFolders.map((f) => (
                          <option key={f.path} value={f.path}>
                            [{KIND_LABELS[f.kind]}] {f.display_name}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        className="button secondary"
                        disabled={busy || !effectiveSingleMoveTarget}
                        onClick={() =>
                          moveMutation.mutate({
                            ids: [activeItem.id],
                            folder: effectiveSingleMoveTarget,
                          })
                        }
                      >
                        移す
                      </button>
                    </div>
                  )}

                  <p className="review-kbd-hint">
                    <kbd>←</kbd> <kbd>→</kbd> 切替 · <kbd>U</kbd> 元の場所へ戻す
                  </p>
                </div>
              ) : undefined
            }
          />
        </ResizableLayout>
      )}
    </section>
  )
}
