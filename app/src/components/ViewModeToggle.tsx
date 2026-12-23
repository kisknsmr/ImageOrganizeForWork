import type { ViewMode } from '../hooks/useViewMode'

type ViewModeToggleProps = {
  mode: ViewMode
  onChange: (mode: ViewMode) => void
}

/** 「写真を並べる」と「1 行ずつ」の切り替え。よく使うので、メニューに入れず外に出しておく */
export function ViewModeToggle({ mode, onChange }: ViewModeToggleProps) {
  return (
    <div className="view-mode-group" role="group" aria-label="並べ方">
      <button
        type="button"
        className={`view-mode-button ${mode === 'grid' ? 'active' : ''}`}
        onClick={() => onChange('grid')}
        aria-pressed={mode === 'grid'}
        title="カードで表示"
        aria-label="カードで表示"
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
        onClick={() => onChange('list')}
        aria-pressed={mode === 'list'}
        title="リストで表示"
        aria-label="リストで表示"
      >
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
          <rect x="1.5" y="2.5" width="13" height="2" rx="1" fill="currentColor" />
          <rect x="1.5" y="7" width="13" height="2" rx="1" fill="currentColor" />
          <rect x="1.5" y="11.5" width="13" height="2" rx="1" fill="currentColor" />
        </svg>
      </button>
    </div>
  )
}
