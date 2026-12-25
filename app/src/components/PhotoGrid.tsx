import type { CSSProperties, DragEvent, ReactNode } from 'react'
import { useRangeSelect } from '../hooks/useRangeSelect'
import type { useViewMode } from '../hooks/useViewMode'
import type { FileItem } from '../types'
import { PickBox } from './PickBox'
import { Thumb } from './Thumb'

type PhotoGridProps = {
  items: FileItem[]
  view: ReturnType<typeof useViewMode>
  selectedIds: number[]
  onSelect: (ids: number[]) => void
  onPreview: (item: FileItem) => void
  /** ファイル名の下に出す 1 行 */
  meta: (item: FileItem) => ReactNode
  /** リスト表示のときだけ、ファイル名の下に足す場所 */
  place?: (item: FileItem) => string
  onDragStart?: (id: number) => (event: DragEvent<HTMLElement>) => void
  disabled?: boolean
}

/** 左上の四角で選べる写真の一覧（ピンボケ・低容量・手動仕分け・ゴミ箱で共用）。写真を押すと大きく見る */
export function PhotoGrid({
  items,
  view,
  selectedIds,
  onSelect,
  onPreview,
  meta,
  place,
  onDragStart,
  disabled = false,
}: PhotoGridProps) {
  const range = useRangeSelect(
    items.map((item) => item.id),
    selectedIds,
    onSelect,
  )
  const selected = new Set(selectedIds)
  const grid = view.mode === 'grid'
  return (
    <div
      className={grid ? 'thumb-grid' : 'thumb-list'}
      style={grid ? ({ ['--thumb-size' as string]: `${view.size}px` } as CSSProperties) : undefined}
    >
      {items.map((item) => (
        <div
          key={item.id}
          role="button"
          tabIndex={0}
          className={`thumb-item ${selected.has(item.id) ? 'selected' : ''}`}
          onClick={(e) => range.press(item.id, e, () => onPreview(item), !disabled)}
          onKeyDown={(e) => {
            if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) {
              e.preventDefault()
              range.press(item.id, e, () => onPreview(item), !disabled)
            }
          }}
          draggable={onDragStart != null}
          onDragStart={onDragStart?.(item.id)}
        >
          <PickBox
            checked={selected.has(item.id)}
            label={item.filename}
            disabled={disabled}
            onPick={(shift) => range.pick(item.id, shift)}
          />
          <Thumb id={item.id} alt={item.filename} compact={!grid} />
          <span title={item.filename}>
            {item.filename}
            {!grid && place && <small title={item.path}>{place(item)}</small>}
          </span>
          <p className="thumb-meta">{meta(item)}</p>
        </div>
      ))}
    </div>
  )
}
