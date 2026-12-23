import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api } from '../api/client'
import { FolderDropPanel } from '../components/FolderDropPanel'
import { Pager } from '../components/Pager'
import { PaneResizer } from '../components/PaneResizer'
import { PreviewPane } from '../components/PreviewPane'
import { QueryState } from '../components/QueryState'
import { ResizableLayout } from '../components/ResizableLayout'
import { Thumb } from '../components/Thumb'
import { ViewMenu } from '../components/ViewMenu'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { useDraggableFiles } from '../hooks/useDraggableFiles'
import { useFitPageSize } from '../hooks/useFitPageSize'
import { useMoveToFolder } from '../hooks/useMoveToFolder'
import { usePageSize } from '../hooks/usePageSize'
import { RANGE_HINT, useRangeSelect } from '../hooks/useRangeSelect'
import { useResizablePane } from '../hooks/useResizablePane'
import { useViewMode } from '../hooks/useViewMode'
import type { FileItem } from '../types'
import { formatDate, formatFileSize, parentFolder, shortFolder } from '../utils/format'

type FilterKind = 'all' | 'none' | 'keep' | 'discard' | 'skip'

const TRIAGE_LABEL = { keep: '残す', discard: '捨てる', skip: 'あとで' } as const

const FILTER_CHIPS: Array<{ id: FilterKind; label: string; dot?: string }> = [
  { id: 'all', label: 'すべて' },
  { id: 'none', label: '未判定' },
  { id: 'keep', label: TRIAGE_LABEL.keep, dot: 'keep' },
  { id: 'discard', label: TRIAGE_LABEL.discard, dot: 'discard' },
  { id: 'skip', label: TRIAGE_LABEL.skip, dot: 'skip' },
]

export function GalleryPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const view = useViewMode('gallery')
  const pane = useResizablePane('gallery')
  const fitPageSize = useFitPageSize(view.mode, view.size, pane.width ?? 320)
  const { pageSize, setting: pageSizeSetting, setPageSize } = usePageSize('gallery', fitPageSize)
  const [page, setPage] = useState(1)
  const [filter, setFilter] = useState<FilterKind>('all')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<FileItem | null>(null)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [showFolderPanel, setShowFolderPanel] = useState(false)

  const params = useMemo(() => {
    const p = new URLSearchParams()
    p.set('page', String(page))
    p.set('limit', String(pageSize))
    if (filter === 'none') {
      p.set('untriaged_only', 'true')
    } else if (filter !== 'all') {
      p.set('triage_status', filter)
    }
    return p
  }, [page, pageSize, filter])

  const files = useQuery({
    queryKey: ['files', page, pageSize, filter],
    queryFn: () => api.files(params),
    placeholderData: keepPreviousData,
  })
  const totalPages = Math.max(1, Math.ceil((files.data?.total ?? 0) / pageSize))
  const folders = useQuery({
    queryKey: ['folders'],
    queryFn: api.folders,
    enabled: showFolderPanel,
  })

  const move = useMoveToFolder(() => setSelectedIds([]))

  const quickTriageMutation = useMutation({
    mutationFn: ({ id, action }: { id: number; action: 'keep' | 'discard' }) => api.triage(id, action),
    onSuccess: async (_res, vars) => {
      toast.success(`「${TRIAGE_LABEL[vars.action]}」に決めました`)
      await files.refetch()
      queryClient.invalidateQueries({ queryKey: ['stats'] })
      queryClient.invalidateQueries({ queryKey: ['files', 'discard'] })
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '判定の更新に失敗しました')
    },
  })

  const onDragStart = useDraggableFiles(selectedIds)

  const rawItems = useMemo(() => files.data?.items ?? [], [files.data?.items])
  const needle = search.trim().toLowerCase()
  const items = useMemo(() => {
    if (!needle) return rawItems
    return rawItems.filter(
      (item) =>
        item.filename.toLowerCase().includes(needle) || item.path.toLowerCase().includes(needle),
    )
  }, [rawItems, needle])

  const range = useRangeSelect(
    items.map((item) => item.id),
    selectedIds,
    setSelectedIds,
  )
  /** ふつうに押すと大きく見る。Ctrl は 1 枚ずつ、Shift は前に押した写真からまとめて選ぶ */
  const press = (item: FileItem, e: { ctrlKey: boolean; metaKey: boolean; shiftKey: boolean }) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey) {
      range.pick(item.id, e.shiftKey)
    } else {
      range.startFrom(item.id)
      setSelected(item)
    }
  }

  return (
    <section className="page wide">
      <div className="toolbar">
        <div className="toolbar-group gallery-filter-bar">
          <input
            type="search"
            className="input gallery-search-input"
            placeholder="このページの中から探す"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="ファイル名やフォルダ名で探す"
          />
          <div className="filter-chips" role="group" aria-label="判定で絞り込み">
            {FILTER_CHIPS.map((chip) => (
              <button
                key={chip.id}
                type="button"
                className={`fchip ${filter === chip.id ? 'active' : ''}`}
                onClick={() => {
                  setFilter(chip.id)
                  setPage(1)
                }}
              >
                {chip.dot && <span className={`status-bead ${chip.dot}`} aria-hidden="true" />}
                {chip.label}
              </button>
            ))}
          </div>
          <span className="muted gallery-count" title={RANGE_HINT}>
            {selectedIds.length > 0 ? (
              <>
                {selectedIds.length} 枚を選択中
                <button type="button" className="wb-btn" onClick={() => setSelectedIds([])}>
                  やめる
                </button>
              </>
            ) : (
              `${(files.data?.total ?? 0).toLocaleString()} 枚`
            )}
          </span>
        </div>
        <div className="toolbar-group">
          <button
            type="button"
            className={`button ghost ${showFolderPanel ? 'active' : ''}`}
            onClick={() => setShowFolderPanel((v) => !v)}
            title="フォルダの一覧を出します。写真を引っぱって移せます"
          >
            フォルダへ移す
          </button>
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
          <Pager page={page} totalPages={totalPages} onChange={setPage} />
        </div>
      </div>

      <ResizableLayout className={`gallery-layout ${showFolderPanel ? 'with-folder' : ''}`} pane={pane}>
        <div>
          <QueryState
            isLoading={files.isPending}
            isError={files.isError}
            error={files.error}
            isEmpty={!files.isPending && !files.isError && items.length === 0}
            loadingMessage="ギャラリーを読み込み中..."
            emptyMessage="該当する画像がありません。"
          />
          {!files.isPending && !files.isError && items.length > 0 && (
            <div
              className={view.mode === 'grid' ? 'thumb-grid' : 'thumb-list'}
              style={
                view.mode === 'grid'
                  ? ({ ['--thumb-size' as string]: `${view.size}px` } as React.CSSProperties)
                  : undefined
              }
            >
              {items.map((item) => {
                const isSelected = selectedIds.includes(item.id)
                return (
                  <div
                    key={item.id}
                    role="button"
                    tabIndex={0}
                    className={`thumb-item gallery-card ${isSelected ? 'selected' : ''}`}
                    draggable
                    onDragStart={onDragStart(item.id)}
                    aria-pressed={isSelected}
                    onClick={(e) => press(item, e)}
                    onKeyDown={(e) => {
                      if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) {
                        e.preventDefault()
                        press(item, e)
                      }
                    }}
                  >
                    <div className="thumb-media">
                      {item.triage_status && (
                        <span
                          className={`status-bead thumb-status-dot ${item.triage_status}`}
                          title={TRIAGE_LABEL[item.triage_status]}
                        />
                      )}
                      <Thumb id={item.id} alt={item.filename} compact={view.mode === 'list'} />
                      <div className="quick-actions">
                        <button
                          type="button"
                          className="qa-btn qa-keep"
                          title="「残す」に決める"
                          onClick={(e) => {
                            e.stopPropagation()
                            quickTriageMutation.mutate({ id: item.id, action: 'keep' })
                          }}
                        >
                          ✓
                        </button>
                        <button
                          type="button"
                          className="qa-btn qa-discard"
                          title="「捨てる」に決める"
                          onClick={(e) => {
                            e.stopPropagation()
                            quickTriageMutation.mutate({ id: item.id, action: 'discard' })
                          }}
                        >
                          ×
                        </button>
                      </div>
                    </div>
                    <span title={item.filename}>
                      {item.filename}
                      {view.mode === 'list' && (
                        <small title={item.path}>{shortFolder(parentFolder(item.path))}</small>
                      )}
                    </span>
                    <p className="thumb-meta">
                      {formatDate(item.mtime)} · {formatFileSize(item.size)}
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
        <PreviewPane item={selected} />
        {showFolderPanel && (
          <FolderDropPanel
            folders={folders.data?.folders ?? []}
            libraryRoot={folders.data?.root_path}
            counts={folders.data?.counts}
            onDropFiles={(folder, ids) => move.mutate({ ids, folder })}
            onFolderCreated={() => void folders.refetch()}
            disabled={move.isPending}
          />
        )}
      </ResizableLayout>
    </section>
  )
}
