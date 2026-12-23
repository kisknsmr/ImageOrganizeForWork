import { useCallback, useEffect, useRef, useState } from 'react'
import type { PhotoGroup } from '../../types'
import { Thumb } from '../Thumb'

/** 1 行の高さ。styles/18-group-cleaner.css の .group-row と揃える */
const ROW_H = 64
/** 見えている範囲の前後に、余分に作っておく行数 */
const EXTRA = 6

type GroupListProps = {
  groups: PhotoGroup[]
  index: number
  onSelect: (group: PhotoGroup) => void
  /** 枚数の下に出す 1 行 */
  meta: (group: PhotoGroup) => string
}

/** 写真つきの組の一覧。数千組あっても重くならないよう、見えている行だけを作る */
export function GroupList({ groups, index, onSelect, meta }: GroupListProps) {
  const ref = useRef<HTMLDivElement>(null)
  const [range, setRange] = useState({ start: 0, end: 20 })

  const measure = useCallback(() => {
    const el = ref.current
    if (!el) return
    const start = Math.max(0, Math.floor(el.scrollTop / ROW_H) - EXTRA)
    const end = Math.ceil((el.scrollTop + el.clientHeight) / ROW_H) + EXTRA
    setRange((prev) => (prev.start === start && prev.end === end ? prev : { start, end }))
  }, [])

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [measure])

  // 選んでいる組が見えなくなったら、そこまで動かす
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const top = index * ROW_H
    if (top < el.scrollTop) el.scrollTop = top
    else if (top + ROW_H > el.scrollTop + el.clientHeight) el.scrollTop = top + ROW_H - el.clientHeight
  }, [index, groups.length])

  return (
    <div className="group-scroll" ref={ref} onScroll={measure} role="listbox" aria-label="組の一覧">
      <div style={{ position: 'relative', height: groups.length * ROW_H }}>
        {groups.slice(range.start, range.end).map((group, offset) => {
          const i = range.start + offset
          const cover = group.items.find((item) => item.id === group.best_id) ?? group.items[0]
          return (
            <button
              key={group.id}
              type="button"
              role="option"
              aria-selected={i === index}
              aria-setsize={groups.length}
              aria-posinset={i + 1}
              className={`group-row ${i === index ? 'selected' : ''}`}
              style={{ top: i * ROW_H }}
              onClick={() => onSelect(group)}
            >
              <span className="group-row-thumb">
                {cover && <Thumb id={cover.id} alt="" compact />}
              </span>
              <span className="group-row-text">
                <b>{group.count} 枚</b>
                <small>{meta(group)}</small>
              </span>
            </button>
          )
        })}
      </div>
    </div>
  )
}
