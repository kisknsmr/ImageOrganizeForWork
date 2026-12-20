import { useQuery } from '@tanstack/react-query'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { api } from '../api/client'

const CLEANUP_TABS = [
  { to: '/similar', label: '類似' },
  { to: '/duplicates', label: '重複' },
  { to: '/blurry', label: 'ピンボケ' },
  { to: '/tiny', label: '極小' },
  { to: '/manual', label: '手動仕分け' },
  { to: '/cleanup', label: '集計' },
]

const CLEANUP_PATHS = new Set(CLEANUP_TABS.map((t) => t.to))

export function ViewTabs() {
  const location = useLocation()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 5000 })

  const total = stats.data?.total ?? 0
  const triaged = stats.data?.triaged ?? 0
  const trashed = stats.data?.trashed ?? 0
  const remaining = Math.max(0, total - triaged)

  const isSortMode = location.pathname === '/preprocess' || location.pathname === '/import'
  const isSettings = location.pathname === '/settings'
  const isCleanup = CLEANUP_PATHS.has(location.pathname)

  if (isSettings || isSortMode) return null

  return (
    <div className="view-tabs-bar">
      <div className="view-tabs" role="tablist" aria-label="ビュー切替">
        <NavLink
          to="/ai-organize"
          role="tab"
          className={({ isActive }) => `view-tab ${isActive ? 'active' : ''}`}
        >
          自動分類
        </NavLink>
        <NavLink
          to="/people"
          role="tab"
          className={({ isActive }) => `view-tab ${isActive ? 'active' : ''}`}
        >
          人物
        </NavLink>
        <NavLink
          to="/triage"
          role="tab"
          className={({ isActive }) => `view-tab ${isActive ? 'active' : ''}`}
        >
          判定
          {remaining > 0 && <span className="view-tab-n">{remaining.toLocaleString()}</span>}
        </NavLink>
        <NavLink
          to="/gallery"
          role="tab"
          className={({ isActive }) => `view-tab ${isActive ? 'active' : ''}`}
        >
          ギャラリー
        </NavLink>
        <Link
          to="/similar"
          role="tab"
          aria-selected={isCleanup}
          className={`view-tab ${isCleanup ? 'active' : ''}`}
        >
          掃除
        </Link>
        <NavLink
          to="/trash"
          role="tab"
          className={({ isActive }) => `view-tab ${isActive ? 'active' : ''}`}
        >
          ゴミ箱
          {trashed > 0 && <span className="view-tab-n">{trashed.toLocaleString()}</span>}
        </NavLink>
      </div>

      {isCleanup && (
        <div className="sub-tabs" role="tablist" aria-label="掃除カテゴリ">
          {CLEANUP_TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              role="tab"
              className={({ isActive }) => `sub-tab ${isActive ? 'active' : ''}`}
            >
              {tab.label}
            </NavLink>
          ))}
        </div>
      )}
    </div>
  )
}
