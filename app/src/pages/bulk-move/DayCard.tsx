import { useState } from 'react'
import { GroupViewer } from '../../components/GroupViewer'
import { MiniThumbs } from '../../components/MiniThumbs'
import { withShift } from '../../hooks/useRangeSelect'
import type { BulkPhoto } from '../../types'
import { dayLabel, homeCounts, lastSegment } from '../../utils/dayGroups'

type DayCardProps = {
  day: string | null
  photos: BulkPhoto[]
  ids: number[]
  /** 絞り込む前の、その日の枚数 */
  dayTotal: number
  folder: string
  homes: string[]
  /** この日の写真のうち、選んでいるもの */
  selected: ReadonlySet<number>
  selectedCount: number
  slots: number
  onPickDay: (shift: boolean) => void
  onPickPhotos: (ids: number[]) => void
}

/** 1 日ぶんの写真。チェックで日ごと、「1枚ずつ選ぶ」で写真ごとに選ぶ */
export function DayCard({
  day,
  photos,
  ids,
  dayTotal,
  folder,
  homes,
  selected,
  selectedCount,
  slots,
  onPickDay,
  onPickPhotos,
}: DayCardProps) {
  const [open, setOpen] = useState(false)
  const all = selectedCount === ids.length
  const label = dayLabel(day)
  const title = `${label} ${ids.length.toLocaleString()} 枚`
  const from = homeCounts(photos, homes)
  const fromText = from
    .slice(0, 2)
    .map((h) => lastSegment(h.path))
    .join('、')
  const selection = { selected, onChange: onPickPhotos }
  return (
    <article className={`card time-card day-card ${selectedCount > 0 ? 'selected' : ''}`}>
      <div className="ai-cat-head">
        <label className="ai-cat-check">
          <input
            type="checkbox"
            checked={all}
            ref={(el) => {
              if (el) el.indeterminate = selectedCount > 0 && !all
            }}
            onChange={(e) => onPickDay(withShift(e))}
          />
          {label}
        </label>
        <span className="status-chip">
          {selectedCount > 0 && !all && `${selectedCount.toLocaleString()} / `}
          {ids.length.toLocaleString()} 枚
        </span>
      </div>
      <div className="day-card-from">
        <span className="muted" title={from.map((h) => `${h.path}（${h.count} 枚）`).join('\n') || undefined}>
          {fromText ? `もと: ${fromText}${from.length > 2 ? ` ほか ${from.length - 2}` : ''}` : 'もとの記録なし'}
          {dayTotal > ids.length && ` · この日は全部で ${dayTotal.toLocaleString()} 枚`}
        </span>
        <button type="button" className="link-button" onClick={() => setOpen(true)}>
          1枚ずつ選ぶ
        </button>
      </div>
      <MiniThumbs
        targets={photos.map((p) => ({
          id: p.id,
          filename: p.filename,
          path: `${folder}\\${p.filename}`,
          contextLabel: label,
        }))}
        total={ids.length}
        allIds={ids}
        slots={slots}
        groupTitle={title}
        corner={(index) => (selected.has(ids[index]) ? '✓' : '')}
        selection={selection}
      />
      {open && <GroupViewer ids={ids} title={title} selection={selection} onClose={() => setOpen(false)} />}
    </article>
  )
}
