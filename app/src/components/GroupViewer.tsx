import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Thumb } from './Thumb'

/** 一度に並べる枚数。多いまとまりは「もっと見る」で続きを出す */
const STEP = 200

type GroupViewerProps = {
  ids: number[]
  title: string
  onClose: () => void
}

/** まとまりの写真を全部並べて見る窓。押した写真は大きく出し、←/→ で続けて見られる */
function GroupViewer({ ids, title, onClose }: GroupViewerProps) {
  const [shown, setShown] = useState(STEP)
  // 大きく見ている写真の順番。null なら一覧
  const [large, setLarge] = useState<number | null>(null)
  const stage = useRef<HTMLDivElement>(null)
  const lastSeen = useRef<HTMLButtonElement>(null)
  const [lastIndex, setLastIndex] = useState<number | null>(null)

  const openAt = (index: number) => {
    const next = Math.min(ids.length - 1, Math.max(0, index))
    setLarge(next)
    setLastIndex(next)
    setShown((n) => Math.max(n, next + 1))
  }
  const back = () => setLarge(null)

  useEffect(() => {
    stage.current?.focus()
  }, [])

  // 一覧に戻ったら、さっき見ていた写真の所を出す
  useEffect(() => {
    if (large === null) lastSeen.current?.scrollIntoView({ block: 'center' })
  }, [large])

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      // この窓を開いている間は、後ろの画面のキー操作を止める
      e.stopPropagation()
      if (e.key === 'Escape') {
        if (large === null) onClose()
        else back()
      } else if (large !== null && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
        e.preventDefault()
        openAt(large + (e.key === 'ArrowLeft' ? -1 : 1))
      }
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
  })

  return createPortal(
    <div className="lightbox-backdrop" onClick={onClose}>
      <div
        ref={stage}
        className="lightbox-stage group-viewer"
        role="dialog"
        aria-modal="true"
        aria-label={`${title} の写真`}
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="lightbox-head">
          <span className="lightbox-title">{title}</span>
          <div className="lightbox-controls">
            {large !== null && (
              <>
                <button type="button" className="wb-btn" onClick={back}>
                  一覧に戻る
                </button>
                <button
                  type="button"
                  className="wb-btn"
                  disabled={large === 0}
                  onClick={() => openAt(large - 1)}
                >
                  ← 前へ
                </button>
                <span className="preview-pos">
                  {large + 1} / {ids.length.toLocaleString()}
                </span>
                <button
                  type="button"
                  className="wb-btn"
                  disabled={large === ids.length - 1}
                  onClick={() => openAt(large + 1)}
                >
                  次へ →
                </button>
              </>
            )}
            <button type="button" className="wb-btn" onClick={onClose}>
              閉じる
            </button>
          </div>
        </div>

        {large !== null ? (
          <div className="lightbox-media">
            <Thumb id={ids[large]} alt={`${large + 1} 枚目`} maxSize={2048} />
          </div>
        ) : (
          <div className="group-viewer-body">
            <div className="group-viewer-grid">
              {ids.slice(0, shown).map((id, index) => (
                <button
                  key={id}
                  ref={index === lastIndex ? lastSeen : undefined}
                  type="button"
                  className={`ai-mini-thumb ai-mini-thumb-btn ${index === lastIndex ? 'is-previewing' : ''}`}
                  title="押すと大きく出します"
                  onClick={() => openAt(index)}
                >
                  <Thumb id={id} alt={`${index + 1} 枚目`} compact />
                </button>
              ))}
            </div>
            {ids.length > shown && (
              <button
                type="button"
                className="button secondary show-more"
                onClick={() => setShown((n) => n + STEP)}
              >
                もっと見る（あと {(ids.length - shown).toLocaleString()} 枚）
              </button>
            )}
          </div>
        )}
      </div>
    </div>,
    document.body,
  )
}

type MorePhotosProps = {
  /** カードに入りきらなかった枚数 */
  remain: number
  /** まとまりの写真全部 */
  ids: number[]
  title: string
}

/** カードの「+7」。押すと、そのまとまりの写真を全部並べて見られる */
export function MorePhotos({ remain, ids, title }: MorePhotosProps) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  return (
    <>
      <button
        ref={button}
        type="button"
        className="ai-mini-more"
        title="押すと、写真を全部並べて見られます"
        aria-label={`残り ${remain.toLocaleString()} 枚も含めて全部見る`}
        onClick={() => setOpen(true)}
      >
        <b>+{remain.toLocaleString()}</b>
        <small>全部見る</small>
      </button>
      {open && (
        <GroupViewer
          ids={ids}
          title={title}
          onClose={() => {
            setOpen(false)
            button.current?.focus()
          }}
        />
      )}
    </>
  )
}
