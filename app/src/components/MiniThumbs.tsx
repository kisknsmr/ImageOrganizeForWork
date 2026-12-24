import type { ComponentProps } from 'react'
import type { PreviewTarget } from '../types'
import { MorePhotos } from './GroupViewer'
import { usePhotoPreview } from './photoPreviewStore'
import { Thumb } from './Thumb'

type MiniThumbsProps = {
  /** 手元にある写真。押すと右に大きく出す */
  targets: PreviewTarget[]
  /** 全部の枚数（手元に無い分も含む） */
  total: number
  /** 全部の写真の番号。「+残り枚数」を押したときに並べる */
  allIds: number[]
  /** 枠の数。入りきらないときは、最後の枠を「+残り枚数」にする */
  slots: number
  /** 右に大きく出したときの見出し */
  groupTitle: string
  /** 写真の右下に重ねる短い文字 */
  corner?: (index: number) => string
  /** 渡すと、「+残り枚数」で開いた窓の中で 1 枚ずつ選べる */
  selection?: ComponentProps<typeof MorePhotos>['selection']
}

/** 自動分類・人物・イベントのカードに並べる、小さい写真 */
export function MiniThumbs({
  targets,
  total,
  allIds,
  slots,
  groupTitle,
  corner,
  selection,
}: MiniThumbsProps) {
  const { activeItem, openPreview } = usePhotoPreview()
  const shown = targets.slice(0, total > slots ? slots - 1 : slots)
  const remain = total - shown.length
  // 写真が少ないカードも、枠の数を揃えて高さを合わせる
  const emptyCount = Math.max(0, slots - shown.length - (remain > 0 ? 1 : 0))
  return (
    <div className="ai-cat-thumbs">
      {shown.map((item, idx) => (
        <button
          key={item.id}
          type="button"
          className={`ai-mini-thumb ai-mini-thumb-btn ${activeItem?.id === item.id ? 'is-previewing' : ''}`}
          title={`${item.filename} — 押すと右に大きく出します`}
          onClick={() => openPreview(item, { items: targets, groupTitle })}
        >
          <Thumb id={item.id} alt={item.filename} compact />
          {corner?.(idx) && <span className="ai-mini-score">{corner(idx)}</span>}
        </button>
      ))}
      {remain > 0 && (
        <MorePhotos remain={remain} ids={allIds} title={groupTitle} selection={selection} />
      )}
      {Array.from({ length: emptyCount }).map((_, idx) => (
        <div key={`empty-${idx}`} className="ai-mini-empty" aria-hidden="true" />
      ))}
    </div>
  )
}
