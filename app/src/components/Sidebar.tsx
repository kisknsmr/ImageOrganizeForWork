import { useQuery } from '@tanstack/react-query'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { api } from '../api/client'
import { NAV_ICON_MAP } from './navIcons'

const CLEANUP_PATHS = new Set([
  '/cleanup',
  '/similar',
  '/duplicates',
  '/blurry',
  '/tiny',
  '/empty-folders',
  '/manual',
])

/**
 * 1 本に統合した左ナビゲーション。
 * 作業フロー順（起点 → AI仕分け → 精査・整理 → 単独の道具）で常時全メニューを表示し、
 * 1280×720 の高さでもスクロールなしで全体が見渡せる密度に設計している。
 */
export function Sidebar() {
  const location = useLocation()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 5000 })

  const isCleanupActive = CLEANUP_PATHS.has(location.pathname)

  const total = stats.data?.total ?? 0
  const triaged = stats.data?.triaged ?? 0
  const trashed = stats.data?.trashed ?? 0
  const remaining = Math.max(0, total - triaged)
  const progressPct = total > 0 ? Math.min(100, (triaged / total) * 100) : 0

  const HomeIcon = NAV_ICON_MAP.home
  const ImportIcon = NAV_ICON_MAP.import
  const AiIcon = NAV_ICON_MAP.ai
  const TriageIcon = NAV_ICON_MAP.manual
  const GalleryIcon = NAV_ICON_MAP.gallery
  const CleanupIcon = NAV_ICON_MAP.cleanup
  const TrashIcon = NAV_ICON_MAP.trash
  const SettingsIcon = NAV_ICON_MAP.settings

  return (
    <aside className="sidebar" aria-label="メインメニュー">
      <div className="sidebar-scroll">
        <div className="nav-section">
          <p className="nav-title">起点</p>
          <nav className="nav-stack" aria-label="起点">
            <NavLink
              to="/import"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="ホーム（対象フォルダの選択・差分取込・リセット）"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <HomeIcon size={17} />
              </span>
              <span className="nav-link-label">ホーム</span>
            </NavLink>
          </nav>
        </div>

        <div className="nav-section">
          <p className="nav-title">AI 仕分け</p>
          <nav className="nav-stack" aria-label="AI 仕分け">
            <NavLink
              to="/ai-organize"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="AI 自動カテゴリー分類・イベント深掘り（クロス）・日時まとめ"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <AiIcon size={17} />
              </span>
              <span className="nav-link-label">自動分類（AI）</span>
            </NavLink>
            <NavLink
              to="/ai-review"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="分類済みフォルダの中身を目視確認し、間違いだけを元に戻す・別分類へ移す"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <svg
                  width="17"
                  height="17"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.45"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h3l1.4 1.6H12.5A1.5 1.5 0 0 1 14 6.1v5.4a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 11.5v-7Z" />
                  <path d="m5.8 9.2 1.5 1.5 3-3.1" />
                </svg>
              </span>
              <span className="nav-link-label">分類確認</span>
            </NavLink>
            <NavLink
              to="/bulk-move"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="違うフォルダに入った写真を、日ごとに選んで別のフォルダへ一気に移す"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <svg
                  width="17"
                  height="17"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.45"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h3l1.4 1.6H12.5A1.5 1.5 0 0 1 14 6.1v5.4a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 11.5v-7Z" />
                  <path d="M5 8.8h5.6M8.6 6.8l2 2-2 2" />
                </svg>
              </span>
              <span className="nav-link-label">まとめて移す</span>
            </NavLink>
            <NavLink
              to="/people"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="顔認識で人物ごとにグループ化し、ハードリンクで人別フォルダ作成"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <svg
                  width="17"
                  height="17"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.45"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <circle cx="8" cy="5.5" r="2.8" />
                  <path d="M2.8 14c.6-2.7 2.6-4.2 5.2-4.2s4.6 1.5 5.2 4.2" />
                </svg>
              </span>
              <span className="nav-link-label">人物（顔認識）</span>
            </NavLink>
          </nav>
        </div>

        <div className="nav-section">
          <p className="nav-title">精査・整理</p>
          <nav className="nav-stack" aria-label="精査と整理">
            <NavLink
              to="/triage"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="1 枚ずつ見て、残す・捨てる・あとでを決めます"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <TriageIcon size={17} />
              </span>
              <span className="nav-link-label">判定</span>
              {remaining > 0 && (
                <span className="nav-link-badge">{remaining.toLocaleString()}</span>
              )}
            </NavLink>
            <NavLink
              to="/gallery"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="ライブラリの一覧・検索・フォルダへドラッグ移動"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <GalleryIcon size={17} />
              </span>
              <span className="nav-link-label">ギャラリー</span>
            </NavLink>
            <Link
              to="/cleanup"
              className={`nav-link ${isCleanupActive ? 'active' : ''}`}
              title="類似・重複・ピンボケ・低容量・手動仕分け"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <CleanupIcon size={17} />
              </span>
              <span className="nav-link-label">掃除・品質</span>
            </Link>
            <NavLink
              to="/trash"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="ゴミ箱（退避済みファイルの一覧と復元・完全削除）"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <TrashIcon size={17} />
              </span>
              <span className="nav-link-label">ゴミ箱</span>
              {trashed > 0 && (
                <span className="nav-link-badge danger">{trashed.toLocaleString()}</span>
              )}
            </NavLink>
          </nav>
        </div>

        <div className="nav-section">
          <p className="nav-title">道具（単独で使う）</p>
          <nav className="nav-stack" aria-label="単独で使う道具">
            <NavLink
              to="/preprocess"
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              title="単独の道具: 選んだフォルダのファイルを、画像 / 動画 / その他に分ける（対象フォルダとは関係ありません）"
            >
              <span className="nav-link-icon" aria-hidden="true">
                <ImportIcon size={17} />
              </span>
              <span className="nav-link-label">種類別に分ける</span>
            </NavLink>
          </nav>
        </div>
      </div>

      <footer className="sidebar-foot">
        <div className="sidebar-progress-mini" title={`判定済み ${triaged.toLocaleString()} / ${total.toLocaleString()} 件 (${progressPct.toFixed(1)}%)`}>
          <div className="sidebar-progress-row">
            <span>判定進捗</span>
            <b>{progressPct.toFixed(0)}%</b>
          </div>
          <div className="meter" aria-hidden="true">
            <div className="meter-fill" style={{ width: `${progressPct}%` }} />
          </div>
        </div>

        <NavLink
          to="/settings"
          className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
          title="ゴミ箱フォルダ・しきい値・ライブラリ設定"
        >
          <span className="nav-link-icon" aria-hidden="true">
            <SettingsIcon size={17} />
          </span>
          <span className="nav-link-label">設定</span>
        </NavLink>
      </footer>
    </aside>
  )
}
