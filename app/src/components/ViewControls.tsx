import type { useViewMode } from '../hooks/useViewMode'
import { ViewModeToggle } from './ViewModeToggle'

type ViewControlsProps = {
  view: ReturnType<typeof useViewMode>
}

/** 並べ方の切り替えと、カード表示のときの写真の大きさ */
export function ViewControls({ view }: ViewControlsProps) {
  return (
    <div className="view-controls" role="toolbar" aria-label="表示設定">
      {view.mode === 'grid' && <SizeControl view={view} />}
      <ViewModeToggle mode={view.mode} onChange={view.setMode} />
    </div>
  )
}

export function SizeControl({ view }: ViewControlsProps) {
  return (
    <label className="size-control" title="写真の大きさ">
      <span>大きさ</span>
      <input
        type="range"
        min={view.sizeMin}
        max={view.sizeMax}
        step={10}
        value={view.size}
        onChange={(e) => view.setSize(Number(e.target.value))}
        aria-label="写真の大きさ"
      />
    </label>
  )
}
