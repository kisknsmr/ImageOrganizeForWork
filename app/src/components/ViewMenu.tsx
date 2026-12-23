import { useEffect, useRef, useState } from 'react'
import type { PageSizeSetting } from '../hooks/usePageSize'
import type { useViewMode } from '../hooks/useViewMode'
import { PageSizeSelect } from './PageSizeSelect'
import { ViewControls } from './ViewControls'

type ViewMenuProps = {
  view: ReturnType<typeof useViewMode>
  /** 1 ページの枚数。ページ送りの無い画面では渡さない */
  pageSize?: {
    setting: PageSizeSetting
    resolved: number
    onChange: (value: PageSizeSetting) => void
  }
}

/** 並べ方・写真の大きさ・1 ページの枚数。たまにしか変えないので、ボタン 1 つにしまっておく */
export function ViewMenu({ view, pageSize }: ViewMenuProps) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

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
      <button
        type="button"
        className={`button ghost ${open ? 'active' : ''}`}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        title="並べ方と写真の大きさを変えます"
      >
        表示
      </button>
      {open && (
        <div className="view-menu-panel" role="group" aria-label="表示の設定">
          <ViewControls
            mode={view.mode}
            size={view.size}
            sizeMin={view.sizeMin}
            sizeMax={view.sizeMax}
            onModeChange={view.setMode}
            onSizeChange={view.setSize}
          />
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
