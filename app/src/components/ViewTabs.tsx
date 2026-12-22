import { NavLink, useLocation } from 'react-router-dom'

const CLEANUP_TABS = [
  { to: '/cleanup', label: '集計' },
  { to: '/similar', label: '類似写真' },
  { to: '/duplicates', label: '重複' },
  { to: '/blurry', label: 'ピンボケ' },
  { to: '/tiny', label: '低容量' },
  { to: '/empty-folders', label: '空フォルダ' },
  { to: '/manual', label: '手動仕分け' },
]

const CLEANUP_PATHS = new Set(CLEANUP_TABS.map((t) => t.to))

/**
 * 掃除・品質グループ内でのみ表示するサブナビゲーション。
 * サイドバーと重複していたメインタブは廃止し、画面の縦スペースと認知負荷を削減した。
 */
export function ViewTabs() {
  const location = useLocation()
  if (!CLEANUP_PATHS.has(location.pathname)) return null

  return (
    <div className="subnav-shell">
      <nav className="sub-tabs" role="tablist" aria-label="掃除・品質カテゴリ">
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
      </nav>
    </div>
  )
}
