import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { AnalysisNotice } from '../components/AnalysisNotice'
import { FolderDropPanel } from '../components/FolderDropPanel'
import { Pager } from '../components/Pager'
import { PaneResizer } from '../components/PaneResizer'
import { PhotoGrid } from '../components/PhotoGrid'
import { PreviewPane } from '../components/PreviewPane'
import { QueryState } from '../components/QueryState'
import { ResizableLayout } from '../components/ResizableLayout'
import { SelectAllButton } from '../components/SelectAllButton'
import { Spinner } from '../components/Spinner'
import { TruncationNotice } from '../components/TruncationNotice'
import { ViewMenu } from '../components/ViewMenu'
import { useBlurryPhotos } from '../hooks/useCleanupQueries'
import { useDraggableFiles } from '../hooks/useDraggableFiles'
import { useFitPageSize } from '../hooks/useFitPageSize'
import { useMoveToFolder } from '../hooks/useMoveToFolder'
import { usePageSize } from '../hooks/usePageSize'
import { useResizablePane } from '../hooks/useResizablePane'
import { useTrash } from '../hooks/useTrash'
import { useViewMode } from '../hooks/useViewMode'
import type { FileItem } from '../types'

export function BlurryPage() {
  const view = useViewMode('blurry')
  const pane = useResizablePane('blurry')
  const fitPageSize = useFitPageSize(view.mode, view.size, pane.width ?? 320)
  const { pageSize, setting: pageSizeSetting, setPageSize } = usePageSize('blurry', fitPageSize)
  const [previewItem, setPreviewItem] = useState<FileItem | null>(null)
  // null = 未編集。既定値はサーバー設定に追従させる
  const [thresholdInput, setThresholdInput] = useState<number | null>(null)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [page, setPage] = useState(1)
  const [showFolderPanel, setShowFolderPanel] = useState(false)

  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  const threshold = thresholdInput ?? settings.data?.defaults.blur_threshold ?? 50
  const blurry = useBlurryPhotos(threshold, settings.isSuccess)
  const folders = useQuery({
    queryKey: ['folders'],
    queryFn: api.folders,
    enabled: showFolderPanel,
  })

  // /api/blurry はしきい値以下を一括で返すため、表示はクライアント側でページングする
  const all = blurry.data?.items ?? []
  const totalPages = Math.max(1, Math.ceil(all.length / pageSize))
  const currentPage = Math.min(page, totalPages)
  const items = all.slice((currentPage - 1) * pageSize, currentPage * pageSize)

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
  const busy = trash.isPending || move.isPending

  return (
    <section className="page wide">
      <header className="page-header">
        <h2>ピンボケ候補</h2>
        <p className="page-subtitle">
          くっきり度が小さいほど、ぼけています。わざと背景をぼかした写真も入るので、確かめてから捨ててください。
        </p>
      </header>
      <AnalysisNotice />
      <div className="toolbar">
        <div className="toolbar-group">
          <span className="status-chip">
            <span className="status-dot" />
            {all.length.toLocaleString()} 枚
          </span>
          <label className="field-inline">
            くっきり度
            <input
              className="input"
              type="number"
              min={1}
              max={100}
              value={threshold}
              onChange={(e) => {
                setThresholdInput(Math.min(100, Math.max(1, Number(e.target.value) || 1)))
                goTo(1)
              }}
              disabled={busy}
            />
            未満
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
          <button
            type="button"
            className={`button ghost ${showFolderPanel ? 'active' : ''}`}
            onClick={() => setShowFolderPanel((v) => !v)}
            title="フォルダの一覧を出します。写真を引っぱって移せます"
          >
            フォルダへ移す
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
          <Pager page={currentPage} totalPages={totalPages} onChange={goTo} disabled={busy} />
        </div>
      </div>
      <TruncationNotice
        info={blurry.data}
        shown={all.length}
        subject="ピンボケ候補"
        hint="くっきり度の数字を下げて絞り込んでください。"
      />
      <QueryState
        isLoading={blurry.isPending}
        isError={blurry.isError}
        error={blurry.error}
        isEmpty={blurry.isSuccess && all.length === 0}
        loadingMessage="ピンボケ候補を読み込み中..."
        emptyMessage="ピンボケ候補は見つかりませんでした。"
      />
      {items.length > 0 && (
        <ResizableLayout className={`gallery-layout ${showFolderPanel ? 'with-folder' : ''}`} pane={pane}>
          <PhotoGrid
            items={items}
            view={view}
            selectedIds={selectedIds}
            onToggle={toggle}
            onPreview={setPreviewItem}
            meta={(item) => `くっきり度 ${typeof item.blur_score === 'number' ? Math.round(item.blur_score) : '-'}`}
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
          {showFolderPanel && (
            <FolderDropPanel
              folders={folders.data?.folders ?? []}
              libraryRoot={folders.data?.root_path}
              counts={folders.data?.counts}
              onDropFiles={(folder, ids) => move.mutate({ ids, folder })}
              disabled={busy}
            />
          )}
        </ResizableLayout>
      )}
    </section>
  )
}
