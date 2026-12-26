import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import { LockIcon } from '../../components/icons'
import { Pager } from '../../components/Pager'
import { PhotoGrid } from '../../components/PhotoGrid'
import { usePhotoPreview } from '../../components/photoPreviewStore'
import { QueryState } from '../../components/QueryState'
import { SelectAllButton } from '../../components/SelectAllButton'
import { Spinner } from '../../components/Spinner'
import { ViewMenu } from '../../components/ViewMenu'
import { useDraggableFiles } from '../../hooks/useDraggableFiles'
import { useFitPageSize } from '../../hooks/useFitPageSize'
import { usePageSize } from '../../hooks/usePageSize'
import { useViewMode } from '../../hooks/useViewMode'
import type { BrowsePhoto, Judge } from '../../types'
import { formatDate, formatFileSize, parentFolder, shortFolder } from '../../utils/format'
import { PutDialog } from '../vault/PutDialog'
import { FilterBar } from './FilterBar'
import { FolderDone } from './FolderDone'
import { MoveSelect } from './MoveSelect'
import { JUDGE_LABEL, type OrganizeVM } from './useOrganize'

/** 左のフォルダ一覧の幅（.organize-layout と合わせる） */
const NAV_WIDTH = 266
/** 1 回にゴミ箱へ送る枚数。多すぎると、終わるまで画面が待たされる */
const TRASH_STEP = 200
const JUDGES: Judge[] = ['keep', 'discard', 'skip']

/** 選んだフォルダの写真を並べて、まとめて決める・移す */
export function PhotoList({ vm }: { vm: OrganizeVM }) {
  const { folder, filter, search, page, selectedIds, busy } = vm
  const view = useViewMode('organize')
  const fitPageSize = useFitPageSize(view.mode, view.size, NAV_WIDTH)
  const { pageSize, setting, setPageSize } = usePageSize('organize', fitPageSize)
  const { openPreview, closePreview } = usePhotoPreview()
  /** 鍵付きフォルダへしまうか、確かめている写真 */
  const [putting, setPutting] = useState<number[] | null>(null)
  const onDragStart = useDraggableFiles(selectedIds)

  const photos = useQuery({
    queryKey: ['browse-photos', folder, filter, search, page, pageSize],
    queryFn: () => api.browsePhotos({ folder, state: filter, search, page, limit: pageSize }),
    enabled: folder !== '',
    placeholderData: keepPreviousData,
  })
  const items = photos.data?.items ?? []
  const ids = photos.data?.ids ?? []
  const total = photos.data?.total ?? 0
  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const picked = selectedIds.length

  // 最後のページの写真を全部決めると、そのページは無くなる
  if (photos.data && !photos.isPlaceholderData && page > totalPages) vm.setPage(totalPages)

  const keepRest = () => {
    const unseen =
      totalPages > 1
        ? `まだ見ていないページの写真も含めて、${total.toLocaleString()} 枚を全部「残す」に決めます。よろしいですか？`
        : null
    if (!unseen || window.confirm(unseen)) vm.judgeMany.mutate({ ids, action: 'keep' })
  }

  const taken = (item: BrowsePhoto) => formatDate(item.taken_at ?? item.mtime)

  return (
    <>
      <FilterBar vm={vm} counts={photos.data?.counts}>
        <ViewMenu
          view={view}
          pageSize={{
            setting,
            resolved: fitPageSize,
            onChange: (size) => {
              setPageSize(size)
              vm.setPage(1)
            },
          }}
        />
        <Pager page={Math.min(page, totalPages)} totalPages={totalPages} onChange={vm.setPage} />
      </FilterBar>

      <QueryState
        isLoading={photos.isPending}
        isError={photos.isError}
        error={photos.error}
        isEmpty={false}
        loadingMessage="写真を読み込み中..."
      />
      {photos.data && total === 0 && <FolderDone vm={vm} counts={photos.data.counts} />}
      <div className={photos.isPlaceholderData ? 'organize-stale' : undefined}>
        <PhotoGrid
          items={items}
          view={view}
          selectedIds={selectedIds}
          onSelect={vm.setSelectedIds}
          onPreview={(item) => openPreview(item, { items, groupTitle: vm.folderName })}
          onOpen={(item) => vm.setView('one', item.id)}
          onDragStart={onDragStart}
          meta={(item) => `${taken(item)} · ${formatFileSize(item.size)}`}
          place={(item) => shortFolder(parentFolder(item.path))}
          overlay={(item) => (
            <>
              {item.triage_status && (
                <span
                  className={`status-bead thumb-status-dot ${item.triage_status}`}
                  title={JUDGE_LABEL[item.triage_status]}
                />
              )}
              <div className="quick-actions">
                {(['keep', 'discard'] as const).map((action) => (
                  <button
                    key={action}
                    type="button"
                    className={`qa-btn qa-${action}`}
                    title={`「${JUDGE_LABEL[action]}」に決める`}
                    disabled={busy}
                    onClick={(e) => {
                      e.stopPropagation()
                      vm.judgeMany.mutate({ ids: [item.id], action })
                    }}
                  >
                    {action === 'keep' ? '✓' : '×'}
                  </button>
                ))}
              </div>
            </>
          )}
        />
      </div>

      {(total > 0 || vm.lastMove || vm.lastJudge) && (
        <div className="bulk-bar organize-bar" role="region" aria-label="選んだ写真をどうするか">
          <div className="bulk-bar-text" aria-live="polite">
            {picked > 0 ? (
              <b>{picked.toLocaleString()} 枚を選択中</b>
            ) : vm.lastJudge ? (
              <span className="row">
                <b>{vm.lastJudge.text}</b>
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={() => vm.undoJudge.mutate(vm.lastJudge!.previous)}
                >
                  元に戻す
                </button>
              </span>
            ) : vm.lastMove && vm.lastMove.moved > 0 ? (
              <span className="row">
                <b>
                  「{vm.lastMoveName}」へ {vm.lastMove.moved.toLocaleString()} 枚を移しました
                </b>
                {vm.lastMove.batch_id && (
                  <button
                    type="button"
                    className="button secondary"
                    disabled={busy || vm.undoMove.isPending}
                    onClick={() => vm.undoMove.mutate(vm.lastMove!.batch_id!)}
                  >
                    元に戻す
                  </button>
                )}
              </span>
            ) : (
              <span className="muted">左上の四角で選びます。写真を2回続けて押すと「1枚ずつ」で開きます</span>
            )}
          </div>
          <div className="row">
            {total > 0 && (
              <SelectAllButton
                selected={picked}
                disabled={busy || items.length === 0}
                hint="このページの写真を全部選びます。"
                onSelectAll={() => vm.setSelectedIds(items.map((item) => item.id))}
                onClear={() => vm.setSelectedIds([])}
              />
            )}
            {picked > 0 && (
              <>
                {JUDGES.filter((action) => action !== filter).map((action) => (
                  <button
                    key={action}
                    type="button"
                    className={`button judge-button ${action}`}
                    disabled={busy}
                    onClick={() => vm.judgeMany.mutate({ ids: selectedIds, action })}
                  >
                    {JUDGE_LABEL[action]}
                  </button>
                ))}
                {filter !== 'none' && (
                  <button
                    type="button"
                    className="button secondary"
                    disabled={busy}
                    onClick={() => vm.judgeMany.mutate({ ids: selectedIds, action: null })}
                  >
                    未判定に戻す
                  </button>
                )}
                <MoveSelect vm={vm} ids={selectedIds} />
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  title="見せたくない写真を暗号化して、パスワードでしか見られないようにします"
                  onClick={() => setPutting(selectedIds)}
                >
                  <LockIcon size={15} />
                  鍵付きへしまう
                </button>
              </>
            )}
            {picked === 0 && filter === 'none' && total > 0 && (
              <button
                type="button"
                className="button"
                disabled={busy || photos.isPlaceholderData}
                title="いらない写真を先に「捨てる」に決めてから押すと、残りを 1 枚ずつ見なくて済みます"
                onClick={keepRest}
              >
                {vm.judgeMany.isPending && <Spinner size={14} inline />}
                {search ? '見つかった' : '残りの'} {total.toLocaleString()} 枚を全部「残す」にする
              </button>
            )}
            {picked === 0 && filter === 'discard' && total > 0 && (
              <button
                type="button"
                className="button danger"
                disabled={busy || photos.isPlaceholderData}
                onClick={() => vm.trash.mutate(ids.slice(0, TRASH_STEP))}
              >
                {vm.trash.isPending && <Spinner size={14} inline />}
                {total > TRASH_STEP
                  ? `${total.toLocaleString()} 枚のうち ${TRASH_STEP} 枚をゴミ箱へ`
                  : `${total.toLocaleString()} 枚をゴミ箱へ`}
              </button>
            )}
          </div>
        </div>
      )}
      {putting && (
        <PutDialog
          ids={putting}
          onClose={() => setPutting(null)}
          onStarted={() => {
            setPutting(null)
            vm.setSelectedIds([])
            closePreview()
          }}
        />
      )}
    </>
  )
}
