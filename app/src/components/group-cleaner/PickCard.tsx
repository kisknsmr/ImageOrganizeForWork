import type { DragEvent, ReactNode } from 'react'
import { api } from '../../api/client'
import type { FileItem } from '../../types'
import { Thumb } from '../Thumb'
import { PICK_PHOTO_SIZE } from './useGroupCleaner'

type PickCardProps = {
  item: FileItem
  discard: boolean
  /** おすすめの 1 枚か */
  best: boolean
  previewing: boolean
  meta: ReactNode
  /** リスト表示。写真が小さいので、一覧用の画像で足りる */
  compact: boolean
  onToggle: (shift: boolean) => void
  onPreview: () => void
  onDragStart: (event: DragEvent<HTMLElement>) => void
}

/** 「残す／捨てる」を選ぶ写真カード */
export function PickCard({
  item,
  discard,
  best,
  previewing,
  meta,
  compact,
  onToggle,
  onPreview,
  onDragStart,
}: PickCardProps) {
  return (
    <article
      className={`pick-card ${discard ? 'discard' : 'keep'} ${previewing ? 'previewing' : ''}`}
      draggable
      onDragStart={onDragStart}
    >
      {/* 小さい写真を下に敷いておき、くっきりした写真が届いたら上に重なる */}
      <button
        type="button"
        className="pick-photo"
        style={{ backgroundImage: `url(${api.thumbnailUrl(item.id)})` }}
        onClick={onPreview}
        title="右に大きく出します"
      >
        <Thumb id={item.id} alt={item.filename} compact={compact} maxSize={compact ? undefined : PICK_PHOTO_SIZE} />
        {best && <span className="pick-best">おすすめ</span>}
      </button>
      <button
        type="button"
        className="pick-toggle"
        aria-pressed={discard}
        aria-label={`${item.filename}: いまは「${discard ? '捨てる' : '残す'}」`}
        title={discard ? '押すと「残す」に変わります' : '押すと「捨てる」に変わります'}
        onClick={(e) => onToggle(e.shiftKey)}
      >
        {discard ? '× 捨てる' : '✓ 残す'}
      </button>
      <p className="pick-name" title={item.filename}>
        {item.filename}
      </p>
      <div className="pick-meta">{meta}</div>
    </article>
  )
}
