import { useEffect, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

type PeopleDialogProps = {
  title: string
  onClose: () => void
  /** 右上の「閉じる」の左に置くもの */
  tools?: ReactNode
  /** 窓を開いている間のキー操作（Esc は閉じる） */
  onKey?: (key: string) => void
  children: ReactNode
}

/** 人物の統合で使う窓。開いている間は、後ろの画面のキー操作を止める */
export function PeopleDialog({ title, onClose, tools, onKey, children }: PeopleDialogProps) {
  const stage = useRef<HTMLDivElement>(null)

  useEffect(() => {
    stage.current?.focus()
  }, [])

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      e.stopPropagation()
      if (e.key === 'Escape') onClose()
      else if (!e.repeat) onKey?.(e.key)
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
  })

  return createPortal(
    <div className="lightbox-backdrop" onClick={onClose}>
      <div
        ref={stage}
        className="lightbox-stage people-dialog"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="lightbox-head">
          <span className="lightbox-title">{title}</span>
          <div className="lightbox-controls">
            {tools}
            <button type="button" className="wb-btn" onClick={onClose}>
              閉じる
            </button>
          </div>
        </div>
        <div className="people-dialog-body">{children}</div>
      </div>
    </div>,
    document.body,
  )
}
