import { useEffect, useRef, useState } from 'react'
import type { PageSizeSetting } from '../hooks/usePageSize'
import type { useViewMode } from '../hooks/useViewMode'
import { PageSizeSelect } from './PageSizeSelect'
import { SizeControl } from './ViewControls'
import { ViewModeToggle } from './ViewModeToggle'

type ViewMenuProps = {
  view: ReturnType<typeof useViewMode>
  /** 1 ページの枚数。ページ送りの無い画面では渡さない */
  pageSize?: {
    setting: PageSizeSetting
    resolved: number
    onChange: (value: PageSizeSetting) => void
  }
}

/** カード／リストの切り替えと、たまにしか変えない設定（写真の大きさ・1 ページの枚数）をしまうボタン */
export function ViewMenu({ view, pageSize }: ViewMenuProps) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const hasSettings = view.mode === 'grid' || pageSize != null

  useEffect(() => {
    if (!open) return
    const onPointerDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('pointerdown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('pointerdown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  return (
    <div className="view-menu" ref={rootRef}>
      <ViewModeToggle mode={view.mode} onChange={view.setMode} />
      <button
        type="button"
        className={`button ghost ${open ? 'active' : ''}`}
        aria-expanded={open}
        disabled={!hasSettings}
        onClick={() => setOpen((v) => !v)}
        title={hasSettings ? '写真の大きさなどを変えます' : 'リスト表示では、変えられる設定がありません'}
      >
        表示
      </button>
      {open && hasSettings && (
        <div className="view-menu-panel" role="group" aria-label="表示の設定">
          {view.mode === 'grid' && <SizeControl view={view} />}
          {pageSize && (
            <PageSizeSelect
              value={pageSize.setting}
              resolved={pageSize.resolved}
              onChange={pageSize.onChange}
            />
          )}
        </div>
      )}
    </div>
  )
}
