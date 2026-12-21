import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api } from '../api/client'
import { FolderDropPanel } from '../components/FolderDropPanel'
import { PaneResizer } from '../components/PaneResizer'
import { PageSizeSelect } from '../components/PageSizeSelect'
import { PreviewPane } from '../components/PreviewPane'
import { QueryState } from '../components/QueryState'
import { ResizableLayout } from '../components/ResizableLayout'
import { ViewControls } from '../components/ViewControls'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { useDraggableFiles } from '../hooks/useDraggableFiles'
import { useFitPageSize } from '../hooks/useFitPageSize'
import { usePageSize } from '../hooks/usePageSize'
import { useResizablePane } from '../hooks/useResizablePane'
import { useViewMode } from '../hooks/useViewMode'
import type { FileItem } from '../types'

type FilterKind = 'all' | 'none' | 'keep' | 'discard' | 'skip'

const FILTER_CHIPS: Array<{ id: FilterKind; label: string; dot?: string }> = [
  { id: 'all', label: 'すべて' },
  { id: 'none', label: '未処理' },
  { id: 'keep', label: 'Keep', dot: 'keep' },
  { id: 'discard', label: 'Discard', dot: 'discard' },
  { id: 'skip', label: 'Skip', dot: 'skip' },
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

  const moveMutation = useMutation({
    mutationFn: ({ ids, folder }: { ids: number[]; folder: string }) => api.batchMoveFile(ids, folder),
    onSuccess: async (res, vars) => {
      const failed = res.failed_ids?.length ?? 0
      const folderLabel = vars.folder.split(/[\\/]/).pop() || vars.folder
      if (failed > 0) {
        toast.warning(`${folderLabel} へ移動: ${res.moved} 件 / 失敗: ${failed} 件`, 'Gallery')
      } else {
        toast.success(`${res.moved} 件を「${folderLabel}」へ移動しました`, 'Gallery')
      }
      setSelectedIds([])
      await files.refetch()
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '移動に失敗しました')
    },
  })

  const quickTriageMutation = useMutation({
    mutationFn: ({ id, action }: { id: number; action: 'keep' | 'discard' }) => api.triage(id, action),
    onSuccess: async (_res, vars) => {
      toast.success(vars.action === 'keep' ? 'Keep に設定しました' : 'Discard に設定しました', 'Gallery')
      await files.refetch()
      queryClient.invalidateQueries({ queryKey: ['stats'] })
      queryClient.invalidateQueries({ queryKey: ['files', 'discard'] })
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '判定の更新に失敗しました')
    },
  })

  const onDragStart = useDraggableFiles(selectedIds)

  const toggleSelected = (id: number) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const handleDrop = (folder: string, ids: number[]) => {
    moveMutation.mutate({ ids, folder })
  }

  const handleFolderCreated = () => {
    folders.refetch()
  }

  const rawItems = useMemo(() => files.data?.items ?? [], [files.data?.items])
  const needle = search.trim().toLowerCase()
  const items = useMemo(() => {
    if (!needle) return rawItems
    return rawItems.filter(
      (item) =>
        item.filename.toLowerCase().includes(needle) || item.path.toLowerCase().includes(needle),
    )
  }, [rawItems, needle])

  return (
    <section className="page wide">
      <div className="toolbar toolbar-stacked">
        {/* 上段: 検索・ステータス絞り込み ＋ 表示切替 */}
        <div className="toolbar-band">
          <div className="toolbar-group gallery-filter-bar">
            <input
              type="search"
              className="input gallery-search-input"
              placeholder="ファイル名・フォルダで絞り込み..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="ファイル名やフォルダで絞り込み"
            />
            <div className="filter-chips" role="group" aria-label="判定ステータスで絞り込み">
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
          </div>

          <div className="toolbar-group">
            <ViewControls
              mode={view.mode}
              size={view.size}
              sizeMin={view.sizeMin}
              sizeMax={view.sizeMax}
              onModeChange={view.setMode}
              onSizeChange={view.setSize}
            />
          </div>
        </div>

        {/* 下段: 件数・選択状態・移動パネル・ページ送り */}
        <div className="toolbar-band">
          <div className="toolbar-group">
            <span className="muted" style={{ fontSize: '0.84rem', fontVariantNumeric: 'tabular-nums' }}>
              全 <b>{(files.data?.total ?? 0).toLocaleString()}</b> 件 · {page} / {totalPages} ページ
            </span>
            {selectedIds.length > 0 && (
              <>
                <span className="status-chip">選択中 {selectedIds.length} 件</span>
                <button
                  type="button"
                  className="button ghost"
                  onClick={() => setSelectedIds([])}
                >
                  選択解除
                </button>
              </>
            )}
          </div>

          <div className="toolbar-group">
            <PageSizeSelect
              value={pageSizeSetting}
              resolved={fitPageSize}
              onChange={(size) => {
                setPageSize(size)
                setPage(1)
              }}
            />
            <button
              className={`button ${showFolderPanel ? '' : 'secondary'}`}
              type="button"
              onClick={() => setShowFolderPanel((v) => !v)}
              title="フォルダパネルでドラッグ＆ドロップ移動"
            >
              {showFolderPanel ? '移動パネルを隠す' : 'フォルダ移動パネル'}
            </button>
            <button
              className="button secondary"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              前へ
            </button>
            <button
              className="button secondary"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              次へ
            </button>
          </div>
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
                    onClick={(e) => {
                      if (e.ctrlKey || e.metaKey || e.shiftKey) {
                        toggleSelected(item.id)
                      } else {
                        setSelected(item)
                      }
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        setSelected(item)
                      }
                    }}
                  >
                    <div className="thumb-media">
                      {item.triage_status && (
                        <span
                          className={`status-bead thumb-status-dot ${item.triage_status}`}
                          title={item.triage_status}
                        />
                      )}
                      <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                      <div className="quick-actions">
                        <button
                          type="button"
                          className="qa-btn qa-keep"
                          title="Keep に設定"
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
                          title="Discard に設定"
                          onClick={(e) => {
                            e.stopPropagation()
                            quickTriageMutation.mutate({ id: item.id, action: 'discard' })
                          }}
                        >
                          ×
                        </button>
                      </div>
                    </div>
                    <span>{item.filename}</span>
                    <p className="thumb-meta">
                      {item.triage_status ? item.triage_status.toUpperCase() : item.content_type ?? item.extension}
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
            onDropFiles={handleDrop}
            onFolderCreated={handleFolderCreated}
            disabled={moveMutation.isPending}
            title="ドロップで移動"
            hint="サムネをここのフォルダへドラッグすると一括移動できます。"
          />
        )}
      </ResizableLayout>
    </section>
  )
}
