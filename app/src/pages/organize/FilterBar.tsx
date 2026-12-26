import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { BrowsePhotos, JudgeFilter } from '../../types'
import { JUDGE_LABEL, type OrganizeVM } from './useOrganize'

const CHIPS: Array<{ id: JudgeFilter; label: string }> = [
  { id: 'none', label: '未判定' },
  { id: 'keep', label: JUDGE_LABEL.keep },
  { id: 'discard', label: JUDGE_LABEL.discard },
  { id: 'skip', label: JUDGE_LABEL.skip },
  { id: 'all', label: '全部' },
]

type FilterBarProps = {
  vm: OrganizeVM
  counts?: BrowsePhotos['counts']
  /** 検索の右に置くもの（ページ送りなど） */
  children?: ReactNode
}

/** 見方の切り替え・判定での絞り込み・検索。「一覧」と「1 枚ずつ」で同じ場所に出す */
export function FilterBar({ vm, counts, children }: FilterBarProps) {
  return (
    <div className="toolbar organize-toolbar">
      <div className="toolbar-group">
        <div className="view-mode-group" role="group" aria-label="見方">
          {(['list', 'one'] as const).map((view) => (
            <button
              key={view}
              type="button"
              className={`view-mode-button ${vm.view === view ? 'active' : ''}`}
              aria-pressed={vm.view === view}
              onClick={() => vm.setView(view)}
            >
              {view === 'list' ? '一覧' : '1枚ずつ'}
            </button>
          ))}
        </div>
        <div className="filter-chips" role="group" aria-label="判定で絞り込み">
          {CHIPS.map(({ id, label }) => (
            <button
              key={id}
              type="button"
              className={`fchip ${vm.filter === id ? 'active' : ''}`}
              aria-pressed={vm.filter === id}
              onClick={() => vm.setFilter(id)}
            >
              {id !== 'all' && id !== 'none' && <span className={`status-bead ${id}`} aria-hidden="true" />}
              {label}
              {counts && <span className="fchip-count">{counts[id].toLocaleString()}</span>}
            </button>
          ))}
        </div>
        {/* 中のフォルダの写真は対象にならないので、直下に写真があるフォルダだけに出す */}
        {(vm.current?.own.total ?? 0) > 0 && (
          <Link
            to={`/ai-organize?cross=${encodeURIComponent(vm.folder)}`}
            className="wb-btn"
            style={{ textDecoration: 'none' }}
            title="このフォルダの写真を日ごとのイベントに分け、同じころに撮ったほかのフォルダの写真も集めます"
          >
            イベント深掘り
          </Link>
        )}
      </div>
      <div className={`toolbar-group organize-find ${children ? 'with-tools' : ''}`}>
        <input
          type="search"
          className="input"
          placeholder={`「${vm.folderName}」の中から探す`}
          aria-label="選んだフォルダの中から、名前で探す"
          value={vm.searchText}
          onChange={(e) => vm.setSearchText(e.target.value)}
        />
        {children}
      </div>
    </div>
  )
}
