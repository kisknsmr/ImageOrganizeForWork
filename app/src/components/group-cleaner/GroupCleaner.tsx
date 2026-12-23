import { useQuery, type QueryKey } from '@tanstack/react-query'
import { useEffect, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode } from 'react'
import { api } from '../../api/client'
import { useDraggableFiles } from '../../hooks/useDraggableFiles'
import { useMoveToFolder } from '../../hooks/useMoveToFolder'
import { useResizablePane } from '../../hooks/useResizablePane'
import { useViewMode } from '../../hooks/useViewMode'
import type { FileItem, PhotoGroup } from '../../types'
import { FolderDropPanel } from '../FolderDropPanel'
import { PaneResizer } from '../PaneResizer'
import { PreviewPane } from '../PreviewPane'
import { ResizableLayout } from '../ResizableLayout'
import { ViewControls } from '../ViewControls'
import { GroupList } from './GroupList'
import { PickCard } from './PickCard'
import { useGroupCleaner } from './useGroupCleaner'

/** 矢印キーや Enter を、その部品自身の操作に使うもの。ここではショートカットを効かせない */
const OWN_KEYS = 'input, select, textarea, button, a, [role="separator"]'

type GroupCleanerProps = {
  /** 一覧の名前（queryKey の先頭と同じ） */
  name: string
  queryKey: QueryKey
  groups: PhotoGroup[]
  /** 操作欄の左側に足すもの（しきい値など） */
  controls?: ReactNode
  /** 写真の下に出す説明 */
  itemMeta: (item: FileItem) => ReactNode
  /** 左の一覧で、枚数の下に出す 1 行 */
  groupMeta: (group: PhotoGroup) => string
  /** 最後まで比べていない組で、おすすめを付けていない理由 */
  unverifiedNote?: string
  /** 1 組も無いときの文 */
  emptyMessage: string
}

/** 似た写真・同じ写真を、1 組ずつ「残す／捨てる」に分けて片付ける画面（類似と重複で共用） */
export function GroupCleaner({
  name,
  queryKey,
  groups,
  controls,
  itemMeta,
  groupMeta,
  unverifiedNote,
  emptyMessage,
}: GroupCleanerProps) {
  const cleaner = useGroupCleaner(name, queryKey, groups)
  const { current, discardIds } = cleaner
  const view = useViewMode(`${name}-cards`, 220)
  const pane = useResizablePane(name)
  const [previewId, setPreviewId] = useState<number | null>(null)
  const [showFolderPanel, setShowFolderPanel] = useState(false)
  const folders = useQuery({ queryKey: ['folders'], queryFn: api.folders, enabled: showFolderPanel })
  const move = useMoveToFolder()
  const onDragStart = useDraggableFiles([])
  const rootRef = useRef<HTMLDivElement>(null)

  // 写真を押すまでは、おすすめの 1 枚（無ければ最初の 1 枚）を大きく出しておく
  const items = current?.items ?? []
  const bestId = current && current.verified !== false ? current.best_id : null
  const pickedIndex = items.findIndex((item) => item.id === previewId)
  const bestIndex = items.findIndex((item) => item.id === bestId)
  const previewIndex = Math.max(0, pickedIndex >= 0 ? pickedIndex : bestIndex)

  // 左のメニューを押して来た直後から Enter が効くように、操作の対象をこの画面に移す
  useEffect(() => rootRef.current?.focus({ preventScroll: true }), [])

  // 毎回登録し直して、いつも今の組に対して動くようにする
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest(OWN_KEYS) || document.querySelector('.lightbox-backdrop')) return
      if (e.key.toLowerCase() === 'z' && !e.repeat) cleaner.undo()
      else if (e.ctrlKey || e.metaKey || e.altKey) return
      else if (e.key === 'Enter' && !e.repeat) cleaner.discard()
      else if (e.key === 'ArrowRight') cleaner.goNext()
      else if (e.key === 'ArrowLeft') cleaner.goPrev()
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  })

  /** マウスで押したボタンに操作の対象が残ると、次の Enter でそのボタンがもう一度押されてしまう */
  const releaseFocus = (e: MouseEvent) => {
    if (e.detail > 0 && document.activeElement instanceof HTMLButtonElement) {
      rootRef.current?.focus({ preventScroll: true })
    }
  }

  const undoLine = (
    <p className="cleaner-undo" role="status">
      {cleaner.lastDiscarded > 0 && (
        <>
          {cleaner.lastDiscarded} 枚を捨てました
          <button type="button" className="wb-btn" onClick={cleaner.undo} title="最後に捨てた組を元の場所へ戻します">
            元に戻す<kbd>Z</kbd>
          </button>
          <span className="muted">この画面で合計 {cleaner.totalDiscarded.toLocaleString()} 枚</span>
        </>
      )}
    </p>
  )

  return (
    <div className="cleaner" ref={rootRef} tabIndex={-1} onClick={releaseFocus}>
      <div className="toolbar">
        <div className="toolbar-group">
          <span className="status-chip">
            <span className="status-dot" />
            {groups.length === 0 ? 0 : (cleaner.index + 1).toLocaleString()} / {groups.length.toLocaleString()} 組
          </span>
          {controls}
        </div>
        <div className="toolbar-group">
          <ViewControls
            mode="grid"
            size={view.size}
            sizeMin={view.sizeMin}
            sizeMax={view.sizeMax}
            onSizeChange={view.setSize}
          />
          <button
            type="button"
            className={`button ghost ${showFolderPanel ? 'active' : ''}`}
            onClick={() => setShowFolderPanel((v) => !v)}
            title="フォルダの一覧を出します。写真を引っぱって移せます"
          >
            フォルダへ移す
          </button>
        </div>
      </div>

      {!current ? (
        <article className="card state-card">
          <p className="state-text">
            {cleaner.totalDiscarded > 0 ? '全部の組を片付けました。' : emptyMessage}
          </p>
          {undoLine}
        </article>
      ) : (
        <ResizableLayout className={`workspace ${showFolderPanel ? 'with-folder' : ''}`} pane={pane}>
          <aside className="pane cleaner-list" aria-label="組の一覧">
            <GroupList groups={groups} index={cleaner.index} onSelect={cleaner.show} meta={groupMeta} />
          </aside>

          <section className="pane" aria-label="この組の写真">
            <div className="pane-body">
              {current.verified === false && unverifiedNote && (
                <p className="muted analyze-note cleaner-note">{unverifiedNote}</p>
              )}
              <div
                className="pick-grid"
                style={
                  {
                    ['--thumb-size' as string]: `${view.size}px`,
                    ['--pick-count' as string]: items.length,
                  } as CSSProperties
                }
              >
                {items.map((item, i) => (
                  <PickCard
                    key={item.id}
                    item={item}
                    discard={discardIds.includes(item.id)}
                    best={item.id === bestId}
                    previewing={i === previewIndex}
                    meta={itemMeta(item)}
                    onToggle={() => cleaner.toggle(item.id)}
                    onPreview={() => setPreviewId(item.id)}
                    onDragStart={onDragStart(item.id)}
                  />
                ))}
              </div>
            </div>
            <footer className="cleaner-bar">
              {undoLine}
              <div className="cleaner-actions">
                <button
                  type="button"
                  className="button cleaner-main"
                  disabled={discardIds.length === 0}
                  onClick={cleaner.discard}
                >
                  {discardIds.length} 枚を捨てて次へ<kbd>Enter</kbd>
                </button>
                <button type="button" className="button secondary" disabled={!cleaner.canPrev} onClick={cleaner.goPrev}>
                  <kbd>←</kbd>前の組
                </button>
                <button
                  type="button"
                  className="button secondary"
                  disabled={!cleaner.canNext}
                  onClick={cleaner.goNext}
                  title="何も捨てずに次の組へ進みます"
                >
                  とばす<kbd>→</kbd>
                </button>
              </div>
            </footer>
          </section>

          <PaneResizer
            onPointerDown={pane.onPointerDown}
            onKeyDown={pane.onKeyDown}
            onReset={pane.reset}
            isResizing={pane.isResizing}
          />
          <PreviewPane
            item={items[previewIndex] ?? null}
            positionLabel={`${previewIndex + 1} / ${items.length}`}
            canPrev={previewIndex > 0}
            canNext={previewIndex < items.length - 1}
            onPrev={() => setPreviewId(items[previewIndex - 1].id)}
            onNext={() => setPreviewId(items[previewIndex + 1].id)}
          />
          {showFolderPanel && (
            <FolderDropPanel
              folders={folders.data?.folders ?? []}
              libraryRoot={folders.data?.root_path}
              counts={folders.data?.counts}
              onDropFiles={(folder, ids) => move.mutate({ ids, folder })}
              disabled={move.isPending}
            />
          )}
        </ResizableLayout>
      )}
    </div>
  )
}
