import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { RANGE_HINT, useRangeSelect, withShift } from '../hooks/useRangeSelect'
import { Thumb } from './Thumb'

/** 一度に並べる枚数。多いまとまりは「もっと見る」で続きを出す */
const STEP = 200

type GroupViewerProps = {
  ids: number[]
  title: string
  onClose: () => void
  /** 渡すと、写真を 1 枚ずつ選べる。onChange には、このまとまりの中で選んでいる写真を全部渡す */
  selection?: { selected: ReadonlySet<number>; onChange: (ids: number[]) => void }
}

/** まとまりの写真を全部並べて見る窓。押した写真は大きく出し、←/→ で続けて見られる */
export function GroupViewer({ ids, title, onClose, selection }: GroupViewerProps) {
  const [shown, setShown] = useState(STEP)
  // 大きく見ている写真の順番。null なら一覧
  const [large, setLarge] = useState<number | null>(null)
  const stage = useRef<HTMLDivElement>(null)
  const lastSeen = useRef<HTMLDivElement>(null)
  const [lastIndex, setLastIndex] = useState<number | null>(null)

  const selected = selection?.selected
  const chosen = useMemo(() => (selected ? ids.filter((id) => selected.has(id)) : []), [ids, selected])
  const range = useRangeSelect(ids, chosen, (next) => selection?.onChange(next))

  const openAt = (index: number) => {
    const next = Math.min(ids.length - 1, Math.max(0, index))
    range.startFrom(ids[next])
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
      } else if (large !== null && selection && e.key === ' ') {
        e.preventDefault()
        if (!e.repeat) range.pick(ids[large], false)
      }
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
  })

  const largeOn = large !== null && selected?.has(ids[large])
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
            {selection && (
              <span className="preview-pos group-viewer-count">
                {chosen.length.toLocaleString()} / {ids.length.toLocaleString()} 枚を選択中
              </span>
            )}
            {large !== null ? (
              <>
                {selection && (
                  <button
                    type="button"
                    className={`wb-btn group-viewer-pick ${largeOn ? 'on' : ''}`}
                    aria-pressed={largeOn}
                    title="スペースキーでも切り替えられます"
                    onClick={() => range.pick(ids[large], false)}
                  >
                    {largeOn ? '✓ 選んでいます' : 'この写真を選ぶ'}
                  </button>
                )}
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
            ) : (
              selection && (
                <button
                  type="button"
                  className="wb-btn"
                  onClick={() => selection.onChange(chosen.length > 0 ? [] : ids)}
                >
                  {chosen.length > 0 ? '選択をやめる' : '全部選ぶ'}
                </button>
              )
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
            {selection && (
              <p className="muted group-viewer-hint">
                左上の四角で選びます。写真を押すと大きく出ます。{RANGE_HINT}。
              </p>
            )}
            <div className="group-viewer-grid">
              {ids.slice(0, shown).map((id, index) => (
                <div
                  key={id}
                  ref={index === lastIndex ? lastSeen : undefined}
                  className={`group-viewer-item ${selected?.has(id) ? 'selected' : ''}`}
                >
                  <button
                    type="button"
                    className={`ai-mini-thumb ai-mini-thumb-btn ${index === lastIndex ? 'is-previewing' : ''}`}
                    title="押すと大きく出します"
                    onClick={(e) => {
                      if (selection && (e.shiftKey || e.ctrlKey || e.metaKey)) range.pick(id, e.shiftKey)
                      else openAt(index)
                    }}
                  >
                    <Thumb id={id} alt={`${index + 1} 枚目`} compact />
                  </button>
                  {selection && (
                    <label className="group-viewer-check">
                      <input
                        type="checkbox"
                        checked={selected?.has(id) ?? false}
                        aria-label={`${index + 1} 枚目を選ぶ`}
                        onChange={(e) => range.pick(id, withShift(e))}
                      />
                    </label>
                  )}
                </div>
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
  /** 渡すと、開いた窓で写真を 1 枚ずつ選べる */
  selection?: GroupViewerProps['selection']
}

/** カードの「+7」。押すと、そのまとまりの写真を全部並べて見られる */
export function MorePhotos({ remain, ids, title, selection }: MorePhotosProps) {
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
          selection={selection}
          onClose={() => {
            setOpen(false)
            button.current?.focus()
          }}
        />
      )}
    </>
  )
}
