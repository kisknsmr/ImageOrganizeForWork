import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { Pager } from '../components/Pager'
import { PaneResizer } from '../components/PaneResizer'
import { PhotoGrid } from '../components/PhotoGrid'
import { PreviewPane } from '../components/PreviewPane'
import { QueryState } from '../components/QueryState'
import { ResizableLayout } from '../components/ResizableLayout'
import { SelectAllButton } from '../components/SelectAllButton'
import { Spinner } from '../components/Spinner'
import { ViewMenu } from '../components/ViewMenu'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { useFitPageSize } from '../hooks/useFitPageSize'
import { useMoveToFolder } from '../hooks/useMoveToFolder'
import { usePageSize } from '../hooks/usePageSize'
import { useResizablePane } from '../hooks/useResizablePane'
import { useViewMode } from '../hooks/useViewMode'
import type { FileItem } from '../types'
import { parentFolder, shortFolder } from '../utils/format'
import { refreshPhotoQueries } from '../utils/photoQueries'

export function TrashPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const view = useViewMode('trash')
  const pane = useResizablePane('trash')
  const fitPageSize = useFitPageSize(view.mode, view.size, pane.width ?? 320)
  const { pageSize, setting: pageSizeSetting, setPageSize } = usePageSize('trash', fitPageSize)
  const [previewItem, setPreviewItem] = useState<FileItem | null>(null)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [destinationFolder, setDestinationFolder] = useState('')
  const [page, setPage] = useState(1)

  const trash = useQuery({
    queryKey: ['trash-items', page, pageSize],
    queryFn: () =>
      api.files(
        new URLSearchParams({
          page: String(page),
          limit: String(pageSize),
          include_trash: 'true',
          status: 'trash',
        }),
      ),
    placeholderData: (prev) => prev,
  })

  const items = trash.data?.items ?? []
  const total = trash.data?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  // 戻す・消すで枚数が減り、いまのページが無くなったら最後のページへ戻す
  if (trash.isSuccess && !trash.isPlaceholderData && page > totalPages) setPage(totalPages)

  // 元の場所を覚えるようになる前に捨てた写真は、戻す先を選んでもらう
  const unknownIds = items
    .filter((item) => selectedIds.includes(item.id) && !item.trashed_from)
    .map((item) => item.id)
  const folders = useQuery({
    queryKey: ['folders'],
    queryFn: api.folders,
    enabled: unknownIds.length > 0,
  })

  const clearSelection = () => setSelectedIds([])
  const toggle = (id: number) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }
  const goTo = (next: number) => {
    setPage(next)
    clearSelection()
  }

  const restore = useMutation({
    mutationFn: (ids: number[]) => api.batchRestore(ids),
    onSuccess: (res) => {
      if (res.failed_ids.length > 0) {
        toast.warning(
          `${res.restored} 枚を戻しました。${res.failed_ids.length} 枚は戻せなかったので、選んだまま残しています`,
        )
      } else {
        toast.success(`${res.restored} 枚を元の場所へ戻しました`)
      }
      setSelectedIds(res.failed_ids)
      refreshPhotoQueries(queryClient)
    },
    onError: (error) => toast.error(getApiErrorMessage(error), '元の場所へ戻せませんでした'),
  })
  const moveTo = useMoveToFolder(clearSelection)

  const removeFromList = useMutation({
    mutationFn: async (ids: number[]) => {
      let removed = 0
      for (const id of ids) {
        try {
          await api.deleteFileRecord(id)
          removed += 1
        } catch {
          // 外せなかった分は、下で枚数を伝える
        }
      }
      return { removed, failed: ids.length - removed }
    },
    onSuccess: ({ removed, failed }) => {
      if (failed > 0) toast.warning(`${removed} 枚を一覧から外しました。${failed} 枚は外せませんでした`)
      else toast.success(`${removed} 枚を一覧から外しました（ファイルはゴミ箱フォルダに残っています）`)
      clearSelection()
      refreshPhotoQueries(queryClient)
    },
    onError: (error) => toast.error(getApiErrorMessage(error), '一覧から外せませんでした'),
  })

  const permanentDelete = useMutation({
    mutationFn: async (ids: number[]) => {
      let deleted = 0
      const blocked: string[] = []
      for (const id of ids) {
        const check = await api.permanentDeleteCheck(id)
        if (!check.allowed) {
          blocked.push(check.blocked_reason ?? '理由は分かりません')
          continue
        }
        try {
          await api.permanentDelete(id)
          deleted += 1
        } catch (error) {
          blocked.push(getApiErrorMessage(error))
        }
      }
      return { deleted, blocked }
    },
    onSuccess: ({ deleted, blocked }) => {
      if (blocked.length > 0) {
        toast.warning(`${deleted} 枚を完全に消しました。${blocked.length} 枚は消していません（${blocked[0]}）`)
      } else {
        toast.success(`${deleted} 枚を完全に消しました`)
      }
      clearSelection()
      refreshPhotoQueries(queryClient)
    },
    onError: (error) => toast.error(getApiErrorMessage(error), '完全に消せませんでした'),
  })

  const deleteSelected = () => {
    if (window.confirm(`${selectedIds.length} 枚を完全に消しますか？この操作は元に戻せません。`)) {
      permanentDelete.mutate(selectedIds)
    }
  }

  const busy =
    restore.isPending || moveTo.isPending || removeFromList.isPending || permanentDelete.isPending
  const cannotAct = busy || selectedIds.length === 0

  return (
    <section className="page wide">
      <header className="page-header">
        <h2>ゴミ箱</h2>
        <p className="page-subtitle">捨てた写真を元の場所へ戻したり、完全に消したりできます。</p>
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
          <button
            type="button"
            className="button btn-count"
            disabled={cannotAct}
            onClick={() => restore.mutate(selectedIds)}
          >
            {restore.isPending ? <Spinner size={14} inline /> : null}
            {selectedIds.length} 枚を元の場所へ戻す
          </button>
          <button
            type="button"
            className="button secondary"
            disabled={cannotAct}
            onClick={() => removeFromList.mutate(selectedIds)}
            title="アプリの一覧から外すだけです。ファイル本体はゴミ箱フォルダに残ります"
          >
            {removeFromList.isPending ? <Spinner size={14} inline /> : null}
            一覧から外す
          </button>
          <button type="button" className="button danger" disabled={cannotAct} onClick={deleteSelected}>
            {permanentDelete.isPending ? <Spinner size={14} inline /> : null}
            完全に消す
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
      {unknownIds.length > 0 && (
        <article className="card">
          <div className="row">
            <p className="muted">選んだうち {unknownIds.length} 枚は、元の場所の記録がありません。戻す先を選んでください。</p>
            <select
              className="input"
              value={destinationFolder}
              onChange={(e) => setDestinationFolder(e.target.value)}
              disabled={busy}
              aria-label="戻す先のフォルダ"
            >
              <option value="">戻す先を選ぶ</option>
              {(folders.data?.folders ?? []).map((folder) => (
                <option key={folder} value={folder}>
                  {folder}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="button"
              disabled={busy || !destinationFolder}
              onClick={() => moveTo.mutate({ ids: unknownIds, folder: destinationFolder })}
            >
              {moveTo.isPending ? <Spinner size={14} inline /> : null}
              {unknownIds.length} 枚をここへ戻す
            </button>
          </div>
        </article>
      )}
      <QueryState
        isLoading={trash.isPending}
        isError={trash.isError}
        error={trash.error}
        isEmpty={trash.isSuccess && total === 0}
        loadingMessage="ゴミ箱を読み込み中..."
        emptyMessage="ゴミ箱は空です。"
      />
      {items.length > 0 && (
        <ResizableLayout className="gallery-layout" pane={pane}>
          <PhotoGrid
            items={items}
            view={view}
            selectedIds={selectedIds}
            onToggle={toggle}
            onPreview={setPreviewItem}
            meta={(item) =>
              item.trashed_from ? (
                <span title={`元の場所: ${item.trashed_from}`}>
                  元: {shortFolder(parentFolder(item.trashed_from))}
                </span>
              ) : (
                '元の場所の記録なし'
              )
            }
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
