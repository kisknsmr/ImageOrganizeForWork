import type { ViewMode } from '../hooks/useViewMode'

type ViewControlsProps = {
  mode: ViewMode
  size: number
  sizeMin: number
  sizeMax: number
  /** 渡さないと、並べ方の切り替えを出さない */
  onModeChange?: (mode: ViewMode) => void
  onSizeChange: (size: number) => void
}

export function ViewControls({
  mode,
  size,
  sizeMin,
  sizeMax,
  onModeChange,
  onSizeChange,
}: ViewControlsProps) {
  return (
    <div className="view-controls" role="toolbar" aria-label="表示設定">
      {onModeChange && (
        <div className="view-mode-group" role="group" aria-label="並べ方">
          <button
            type="button"
            className={`view-mode-button ${mode === 'grid' ? 'active' : ''}`}
            onClick={() => onModeChange('grid')}
            aria-pressed={mode === 'grid'}
            title="写真を並べて表示"
            aria-label="写真を並べて表示"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <rect x="1.5" y="1.5" width="5.5" height="5.5" rx="1" fill="currentColor" />
              <rect x="9" y="1.5" width="5.5" height="5.5" rx="1" fill="currentColor" />
              <rect x="1.5" y="9" width="5.5" height="5.5" rx="1" fill="currentColor" />
              <rect x="9" y="9" width="5.5" height="5.5" rx="1" fill="currentColor" />
            </svg>
          </button>
          <button
            type="button"
            className={`view-mode-button ${mode === 'list' ? 'active' : ''}`}
            onClick={() => onModeChange('list')}
            aria-pressed={mode === 'list'}
            title="1 行ずつ表示"
            aria-label="1 行ずつ表示"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <rect x="1.5" y="2.5" width="13" height="2" rx="1" fill="currentColor" />
              <rect x="1.5" y="7" width="13" height="2" rx="1" fill="currentColor" />
              <rect x="1.5" y="11.5" width="13" height="2" rx="1" fill="currentColor" />
            </svg>
          </button>
        </div>
      )}
      {mode === 'grid' && (
        <label className="size-control" title="写真の大きさ">
          <span>大きさ</span>
          <input
            type="range"
            min={sizeMin}
            max={sizeMax}
            step={10}
            value={size}
            onChange={(e) => onSizeChange(Number(e.target.value))}
            aria-label="写真の大きさ"
          />
        </label>
      )}
    </div>
  )
}
