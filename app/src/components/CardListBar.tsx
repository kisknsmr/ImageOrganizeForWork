import type { ReactNode } from 'react'
import { RANGE_HINT } from '../hooks/useRangeSelect'
import type { useViewMode } from '../hooks/useViewMode'
import { ViewModeToggle } from './ViewModeToggle'

type CardListBarProps = {
  view: ReturnType<typeof useViewMode>
  /** 件数など */
  children: ReactNode
}

/** 自動分類・人物・イベントの一覧の上に出す 1 行。件数と、カード／リストの切り替え */
export function CardListBar({ view, children }: CardListBarProps) {
  return (
    <div className="card-list-bar">
      <span className="muted">{children}</span>
      <span className="muted card-list-hint">{RANGE_HINT}</span>
      <ViewModeToggle mode={view.mode} onChange={view.setMode} />
    </div>
  )
}
