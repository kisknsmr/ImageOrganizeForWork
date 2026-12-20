import { useQuery } from '@tanstack/react-query'
import { Link, useLocation } from 'react-router-dom'
import { API_PORT, api } from '../api/client'
import { BrandIcon } from './icons'
import { useTriageHistory } from './triageHistoryStore'
import { getJobActiveLabel } from './useJobStatus'

export function Topbar() {
  const location = useLocation()
  const { pacePerHour } = useTriageHistory()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 5000 })
  const job = useQuery({
    queryKey: ['scanStatus'],
    queryFn: api.scanStatus,
    refetchInterval: (query) => (query.state.data?.running ? 500 : 3000),
  })

  const isSortMode = location.pathname === '/preprocess' || location.pathname === '/import'
  const total = stats.data?.total ?? 0
  const triaged = stats.data?.triaged ?? 0
  const remaining = Math.max(0, total - triaged)
  const running = job.data?.running ?? false

  return (
    <header className="topbar">
      <Link to="/triage" className="topbar-brand" title="PhotoSortX 判定へ">
        <span className="topbar-brand-icon">
          <BrandIcon size={30} />
        </span>
        <span className="topbar-brand-text">
          <span className="topbar-brand-name">
            Photo<b>Sort</b>X
          </span>
          <span className="topbar-brand-sub">DARKROOM CONSOLE</span>
        </span>
      </Link>

      <nav className="mode-switch" role="tablist" aria-label="モード切替">
        <Link
          to="/preprocess"
          role="tab"
          aria-selected={isSortMode}
          className={`mode-btn ${isSortMode ? 'active' : ''}`}
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M4 5h6l2 3h8v11H4z" />
            <path d="M4 12h16" />
          </svg>
          分ける
        </Link>
        <Link
          to="/triage"
          role="tab"
          aria-selected={!isSortMode}
          className={`mode-btn ${!isSortMode ? 'active' : ''}`}
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <rect x="3" y="4" width="18" height="14" rx="2" />
            <circle cx="9" cy="10" r="1.6" />
            <path d="M21 15l-4.5-4.5L9 18" />
          </svg>
          整理する
          {total > 0 && (
            <span className="mode-btn-cnt">
              {remaining > 0 ? `残り ${remaining.toLocaleString()}` : '完了'}
            </span>
          )}
        </Link>
      </nav>

      <div className="topbar-status">
        <span className={`api-led ${running ? 'busy' : ''}`}>
          <i aria-hidden="true" />
          {running
            ? `${getJobActiveLabel(job.data?.kind)} ${job.data?.percent ?? 0}%`
            : `API 接続中 · 127.0.0.1:${API_PORT}`}
        </span>
        {pacePerHour > 0 ? (
          <span className="topbar-pace">
            処理ペース <b>{pacePerHour.toLocaleString()}</b> 枚/時
          </span>
        ) : total > 0 ? (
          <span className="topbar-pace">
            判定 <b>{triaged.toLocaleString()}</b> / {total.toLocaleString()}
          </span>
        ) : null}
      </div>
    </header>
  )
}
