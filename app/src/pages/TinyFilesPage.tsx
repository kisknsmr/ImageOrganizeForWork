import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { PaneResizer } from '../components/PaneResizer'
import { PhotoGrid } from '../components/PhotoGrid'
import { PreviewPane } from '../components/PreviewPane'
import { QueryState } from '../components/QueryState'
import { ResizableLayout } from '../components/ResizableLayout'
import { SelectAllButton } from '../components/SelectAllButton'
import { Spinner } from '../components/Spinner'
import { TruncationNotice } from '../components/TruncationNotice'
import { ViewMenu } from '../components/ViewMenu'
import { useResizablePane } from '../hooks/useResizablePane'
import { useTrash } from '../hooks/useTrash'
import { useViewMode } from '../hooks/useViewMode'
import type { FileItem } from '../types'
import { formatFileSize, parentFolder, shortFolder } from '../utils/format'

export function TinyFilesPage() {
  const view = useViewMode('tiny')
  const pane = useResizablePane('tiny')
  const [previewItem, setPreviewItem] = useState<FileItem | null>(null)
  const [maxSizeKb, setMaxSizeKb] = useState(10)
  const [selectedIds, setSelectedIds] = useState<number[]>([])

  const tiny = useQuery({
    queryKey: ['tiny', maxSizeKb],
    queryFn: () => api.tiny(maxSizeKb),
  })
  const items = tiny.data?.items ?? []

  const clearSelection = () => setSelectedIds([])
  const toggle = (id: number) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }
  const trash = useTrash(clearSelection)
  const busy = trash.isPending

  return (
    <section className="page wide">
      <header className="page-header">
        <h2>低容量ファイル</h2>
        <p className="page-subtitle">
          サイズがとても小さいファイルです。壊れた写真や、アプリが作った小さな画像が見つかります。
        </p>
      </header>
      <div className="toolbar">
        <div className="toolbar-group">
          <span className="status-chip">
            <span className="status-dot" />
            {items.length.toLocaleString()} 枚
          </span>
          <label className="field-inline">
            大きさ
            <input
              className="input"
              type="number"
              min={1}
              max={100000}
              value={maxSizeKb}
              onChange={(e) => {
                setMaxSizeKb(Math.max(1, Number(e.target.value) || 1))
                clearSelection()
              }}
              disabled={busy}
            />
            KB 未満
          </label>
          <SelectAllButton
            selected={selectedIds.length}
            onSelectAll={() => setSelectedIds(items.map((item) => item.id))}
            onClear={clearSelection}
            disabled={busy || !items.length}
          />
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
          <ViewMenu view={view} />
        </div>
      </div>
      <TruncationNotice
        info={tiny.data}
        shown={items.length}
        subject="低容量ファイル"
        hint="大きさの数字を下げて絞り込んでください。"
      />
      <QueryState
        isLoading={tiny.isPending}
        isError={tiny.isError}
        error={tiny.error}
        isEmpty={tiny.isSuccess && items.length === 0}
        loadingMessage="低容量ファイルを探しています..."
        emptyMessage="該当するファイルは見つかりませんでした。"
      />
      {items.length > 0 && (
        <ResizableLayout className="gallery-layout" pane={pane}>
          <PhotoGrid
            items={items}
            view={view}
            selectedIds={selectedIds}
            onToggle={toggle}
            onPreview={setPreviewItem}
            meta={(item) => (
              <span title={item.path}>
                {formatFileSize(item.size)} · {shortFolder(parentFolder(item.path))}
              </span>
            )}
            disabled={busy}
          />
          <PaneResizer
            onPointerDown={pane.onPointerDown}
            onKeyDown={pane.onKeyDown}
            onReset={pane.reset}
            isResizing={pane.isResizing}
          />
          <PreviewPane item={previewItem} emptyMessage="写真を押すと、ここに大きく出ます。" />
        </ResizableLayout>
      )}
    </section>
  )
}
