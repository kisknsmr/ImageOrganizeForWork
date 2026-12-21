import { useResizablePane } from '../hooks/useResizablePane'
import { PaneResizer } from './PaneResizer'
import { usePhotoPreview } from './photoPreviewStore'
import { PreviewPane } from './PreviewPane'
import { ResizableLayout } from './ResizableLayout'

/**
 * アプリ右端にドッキングする共通写真インスペクターペイン。
 * AI 自動分類・人物・クロスイベント・日時まとめなど、どの画面でもサムネイルをクリックすると
 * 右側に大きめの写真と詳細データ（EXIF・カメラ・GPS・サイズ・パス）が表示され、
 * リサイズや ←/→ キーでの連続確認ができる。
 */
export function GlobalPreviewDock() {
  const {
    activeItem,
    groupTitle,
    items,
    activeIndex,
    isOpen,
    closePreview,
    goPrev,
    goNext,
    canPrev,
    canNext,
  } = usePhotoPreview()
  const pane = useResizablePane('global-inspector')

  if (!isOpen || !activeItem) return null

  const positionLabel =
    items.length > 1 && activeIndex >= 0 ? `${activeIndex + 1} / ${items.length}` : undefined

  return (
    <ResizableLayout className="inspector-dock-wrap" pane={pane}>
      <PaneResizer
        onPointerDown={pane.onPointerDown}
        onKeyDown={pane.onKeyDown}
        onReset={pane.reset}
        isResizing={pane.isResizing}
      />
      <div className="inspector-dock">
        <PreviewPane
          item={activeItem}
          groupTitle={groupTitle}
          positionLabel={positionLabel}
          onPrev={items.length > 1 ? goPrev : undefined}
          onNext={items.length > 1 ? goNext : undefined}
          canPrev={canPrev}
          canNext={canNext}
          onClose={closePreview}
          docked
        />
      </div>
    </ResizableLayout>
  )
}
