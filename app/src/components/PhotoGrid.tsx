import type { CSSProperties, DragEvent, ReactNode } from 'react'
import { useRangeSelect } from '../hooks/useRangeSelect'
import type { useViewMode } from '../hooks/useViewMode'
import type { FileItem } from '../types'
import { PickBox } from './PickBox'
import { Thumb } from './Thumb'

type PhotoGridProps<Item extends FileItem> = {
  items: Item[]
  view: ReturnType<typeof useViewMode>
  selectedIds: number[]
  onSelect: (ids: number[]) => void
  onPreview: (item: Item) => void
  /** 2 回続けて押したとき */
  onOpen?: (item: Item) => void
  /** ファイル名の下に出す 1 行 */
  meta: (item: Item) => ReactNode
  /** リスト表示のときだけ、ファイル名の下に足す場所 */
  place?: (item: Item) => string
  /** 写真の上に重ねるもの（判定の印・すぐ決めるボタン） */
  overlay?: (item: Item) => ReactNode
  onDragStart?: (id: number) => (event: DragEvent<HTMLElement>) => void
  disabled?: boolean
}

/** 左上の四角で選べる写真の一覧（フォルダ別に整理・ピンボケ・低容量・手動仕分け・ゴミ箱で共用）。写真を押すと大きく見る */
export function PhotoGrid<Item extends FileItem>({
  items,
  view,
  selectedIds,
  onSelect,
  onPreview,
  onOpen,
  meta,
  place,
  overlay,
  onDragStart,
  disabled = false,
}: PhotoGridProps<Item>) {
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
          onDoubleClick={onOpen && (() => onOpen(item))}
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
          {overlay ? (
            <div className="thumb-media">
              {overlay(item)}
              <Thumb id={item.id} alt={item.filename} compact={!grid} />
            </div>
          ) : (
            <Thumb id={item.id} alt={item.filename} compact={!grid} />
          )}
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
