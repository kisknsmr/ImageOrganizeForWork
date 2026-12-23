import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { FolderDropPanel } from '../components/FolderDropPanel'
import { Pager } from '../components/Pager'
import { PaneResizer } from '../components/PaneResizer'
import { PhotoGrid } from '../components/PhotoGrid'
import { PreviewPane } from '../components/PreviewPane'
import { QueryState } from '../components/QueryState'
import { ResizableLayout } from '../components/ResizableLayout'
import { SelectAllButton } from '../components/SelectAllButton'
import { Spinner } from '../components/Spinner'
import { ViewMenu } from '../components/ViewMenu'
import { useDraggableFiles } from '../hooks/useDraggableFiles'
import { useFitPageSize } from '../hooks/useFitPageSize'
import { useMoveToFolder } from '../hooks/useMoveToFolder'
import { usePageSize } from '../hooks/usePageSize'
import { useResizablePane } from '../hooks/useResizablePane'
import { useTrash } from '../hooks/useTrash'
import { useViewMode } from '../hooks/useViewMode'
import type { FileItem } from '../types'
import { formatDate, formatFileSize } from '../utils/format'

export function ManualSortPage() {
  const view = useViewMode('manual-sort')
  const pane = useResizablePane('manual-sort')
  const fitPageSize = useFitPageSize(view.mode, view.size, pane.width ?? 320)
  const { pageSize, setting: pageSizeSetting, setPageSize } = usePageSize('manual-sort', fitPageSize)
  const [previewItem, setPreviewItem] = useState<FileItem | null>(null)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [destinationFolder, setDestinationFolder] = useState('')
  const [page, setPage] = useState(1)

  const files = useQuery({
    queryKey: ['manual-files', page, pageSize],
    queryFn: () => api.files(new URLSearchParams({ page: String(page), limit: String(pageSize) })),
    placeholderData: (prev) => prev,
  })
  const folders = useQuery({ queryKey: ['folders'], queryFn: api.folders })

  const items = files.data?.items ?? []
  const total = files.data?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  // 移す・捨てるで枚数が減り、いまのページが無くなったら最後のページへ戻す
  if (files.isSuccess && !files.isPlaceholderData && page > totalPages) setPage(totalPages)

  const clearSelection = () => setSelectedIds([])
  const toggle = (id: number) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }
  const goTo = (next: number) => {
    setPage(next)
    clearSelection()
  }

  const trash = useTrash(clearSelection)
  const move = useMoveToFolder(clearSelection)
  const onDragStart = useDraggableFiles(selectedIds)
  const busy = move.isPending || trash.isPending

  return (
    <section className="page wide">
      <header className="page-header">
        <h2>手動仕分け</h2>
        <p className="page-subtitle">選んだ写真を好きなフォルダへ移します。右のフォルダへ、写真を引っぱっても移せます。</p>
      </header>
      <div className="toolbar">
        <div className="toolbar-group">
          <span className="status-chip">
            <span className="status-dot" />
            {total.toLocaleString()} 枚
          </span>
          <SelectAllButton
            selected={selectedIds.length}
            onSelectAll={() => setSelectedIds(items.map((item) => item.id))}
            onClear={clearSelection}
            disabled={busy || !items.length}
          />
          <select
            className="input toolbar-select"
            value={destinationFolder}
            onChange={(e) => setDestinationFolder(e.target.value)}
            disabled={busy}
            aria-label="移す先のフォルダ"
          >
            <option value="">移す先を選ぶ</option>
            {(folders.data?.folders ?? []).map((folder) => (
              <option key={folder} value={folder}>
                {folder}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="button btn-count"
            disabled={busy || !selectedIds.length || !destinationFolder}
            onClick={() => move.mutate({ ids: selectedIds, folder: destinationFolder })}
          >
            {move.isPending ? <Spinner size={14} inline /> : null}
            {selectedIds.length} 枚を移す
          </button>
          <button
            type="button"
            className="button danger btn-count"
            disabled={busy || !selectedIds.length}
            onClick={() => trash.mutate(selectedIds)}
          >
            {trash.isPending ? <Spinner size={14} inline /> : null}
            {selectedIds.length} 枚を捨てる
          </button>
        </div>
        <div className="toolbar-group">
          <ViewMenu
            view={view}
            pageSize={{
              setting: pageSizeSetting,
              resolved: fitPageSize,
              onChange: (size) => {
                setPageSize(size)
                goTo(1)
              },
            }}
          />
          <Pager page={page} totalPages={totalPages} onChange={goTo} disabled={busy} />
        </div>
      </div>
      <QueryState
        isLoading={files.isPending}
        isError={files.isError || folders.isError}
        error={files.error ?? folders.error}
        isEmpty={files.isSuccess && total === 0}
        loadingMessage="写真を読み込み中..."
        emptyMessage="写真がありません。ホームで対象フォルダを取り込んでください。"
      />
      {items.length > 0 && (
        <ResizableLayout className="gallery-layout with-folder" pane={pane}>
          <PhotoGrid
            items={items}
            view={view}
            selectedIds={selectedIds}
            onToggle={toggle}
            onPreview={setPreviewItem}
            meta={(item) => `${formatDate(item.mtime)} · ${formatFileSize(item.size)}`}
            onDragStart={onDragStart}
            disabled={busy}
          />
          <PaneResizer
            onPointerDown={pane.onPointerDown}
            onKeyDown={pane.onKeyDown}
            onReset={pane.reset}
            isResizing={pane.isResizing}
          />
          <PreviewPane item={previewItem} emptyMessage="写真を押すと、ここに大きく出ます。" />
          <FolderDropPanel
            folders={folders.data?.folders ?? []}
            libraryRoot={folders.data?.root_path}
            counts={folders.data?.counts}
            onDropFiles={(folder, ids) => move.mutate({ ids, folder })}
            onFolderCreated={(path) => {
              void folders.refetch()
              setDestinationFolder(path)
            }}
            disabled={busy}
          />
        </ResizableLayout>
      )}
    </section>
  )
}
