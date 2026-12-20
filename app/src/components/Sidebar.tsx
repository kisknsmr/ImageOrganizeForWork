import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { NAV_ICON_MAP } from './navIcons'
import { useTriageHistory } from './triageHistoryStore'
import { getApiErrorMessage, useToast } from './useToast'

const CLEANUP_PATHS = new Set([
  '/similar',
  '/duplicates',
  '/blurry',
  '/tiny',
  '/manual',
  '/cleanup',
])

const ACTION_DOT_LABEL: Record<string, string> = {
  keep: 'Keep',
  discard: 'Discard',
  skip: 'Skip',
}

export function Sidebar() {
  const location = useLocation()
  const navigate = useNavigate()
  const toast = useToast()
  const queryClient = useQueryClient()
  const { history, triggerUndo } = useTriageHistory()

  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 5000 })
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings, staleTime: 30_000 })

  const resetAnalysis = useMutation({
    mutationFn: (rootPath: string) => api.analyzeReset(rootPath),
    onSuccess: (res) => {
      toast.success(`${res.reset}件を未解析に戻しました`, 'Reset')
      queryClient.invalidateQueries()
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '解析結果のリセットに失敗しました')
    },
  })

  const handleResetAnalysis = () => {
    const rootPath = stats.data?.root_path
    if (!rootPath) return
    const analyzed = stats.data?.analyzed ?? 0
    const confirmed = window.confirm(
      `現在のライブラリ「${rootPath}」の解析結果をリセットします。\n` +
        `解析済み ${analyzed}件が未解析に戻り、再度 Start Analyze が必要になります。\n` +
        '（Keep/Discard等の判定やゴミ箱の状態は変わりません）\n実行しますか？',
    )
    if (confirmed) resetAnalysis.mutate(rootPath)
  }

  const handleSidebarUndo = () => {
    if (location.pathname !== '/triage') {
      navigate('/triage')
      return
    }
    triggerUndo()
  }

  const isSortMode = location.pathname === '/preprocess' || location.pathname === '/import'
  const isCleanupActive = CLEANUP_PATHS.has(location.pathname)

  const total = stats.data?.total ?? 0
  const analyzed = stats.data?.analyzed ?? 0
  const triaged = stats.data?.triaged ?? 0
  const trashed = stats.data?.trashed ?? 0
  const remaining = Math.max(0, total - triaged)
  const progressPct = total > 0 ? Math.min(100, (triaged / total) * 100) : 0

  const AiIcon = NAV_ICON_MAP.ai
  const TriageIcon = NAV_ICON_MAP.manual
  const GalleryIcon = NAV_ICON_MAP.gallery
  const CleanupIcon = NAV_ICON_MAP.cleanup
  const TrashIcon = NAV_ICON_MAP.trash
  const SettingsIcon = NAV_ICON_MAP.settings
  const ImportIcon = NAV_ICON_MAP.import
  const HomeIcon = NAV_ICON_MAP.home
  const ResetIcon = NAV_ICON_MAP.reset

  return (
    <aside className="sidebar">
      <div className="sidebar-scroll">
        {isSortMode ? (
          <div className="nav-section">
            <p className="nav-title">分ける・取込</p>
            <nav className="nav-stack" aria-label="分けるメニュー">
              <NavLink
                to="/preprocess"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                title="フォルダ構成を保ったまま 01 Pictures / 02 Movies / 03 Others へ振り分け"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <ImportIcon size={16} />
                </span>
                <span className="nav-link-label">種類別に分ける</span>
              </NavLink>
              <NavLink
                to="/import"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                title="対象フォルダのスキャン・解析と進捗状況"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <HomeIcon size={16} />
                </span>
                <span className="nav-link-label">取込・解析</span>
                {total > 0 && <span className="nav-link-badge">{total.toLocaleString()}</span>}
              </NavLink>
            </nav>
          </div>
        ) : (
          <div className="nav-section">
            <p className="nav-title">整理の道具</p>
            <nav className="nav-stack" aria-label="整理メニュー">
              <NavLink
                to="/ai-organize"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                title="AI が内容からゴルフ・食事などのカテゴリーフォルダを自動発見して仕分け"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <AiIcon size={16} />
                </span>
                <span className="nav-link-label">自動分類（AI）</span>
              </NavLink>

              <NavLink
                to="/people"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                title="顔認識で人物ごとにグループ化し、NTFS ハードリンクで人別フォルダを作成"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <svg
                    width="16"
                    height="16"
                    viewBox="0 0 16 16"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.4"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <circle cx="8" cy="5.5" r="2.8" />
                    <path d="M2.8 14c.6-2.7 2.6-4.2 5.2-4.2s4.6 1.5 5.2 4.2" />
                  </svg>
                </span>
                <span className="nav-link-label">人物（顔認識）</span>
              </NavLink>

              <NavLink
                to="/triage"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                title="Keep / Discard / Skip でテンポ良く判定"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <TriageIcon size={16} />
                </span>
                <span className="nav-link-label">判定</span>
                {remaining > 0 && (
                  <span className="nav-link-badge">{remaining.toLocaleString()}</span>
                )}
              </NavLink>

              <NavLink
                to="/gallery"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                title="ライブラリの一覧・検索・ステータス絞り込み"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <GalleryIcon size={16} />
                </span>
                <span className="nav-link-label">ギャラリー</span>
                {total > 0 && <span className="nav-link-badge">{total.toLocaleString()}</span>}
              </NavLink>

              <Link
                to="/similar"
                className={`nav-link ${isCleanupActive ? 'active' : ''}`}
                title="類似・重複・ピンボケ・極小・手動仕分け・スマート整理"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <CleanupIcon size={16} />
                </span>
                <span className="nav-link-label">掃除</span>
              </Link>

              <NavLink
                to="/trash"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                title="ゴミ箱（退避済みファイルの一覧と復元）"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <TrashIcon size={16} />
                </span>
                <span className="nav-link-label">ゴミ箱</span>
                {trashed > 0 && (
                  <span className="nav-link-badge danger">{trashed.toLocaleString()}</span>
                )}
              </NavLink>

              <NavLink
                to="/settings"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                title="保存先・ライブラリ設定"
              >
                <span className="nav-link-icon" aria-hidden="true">
                  <SettingsIcon size={16} />
                </span>
                <span className="nav-link-label">設定</span>
              </NavLink>
            </nav>
          </div>
        )}

        <div className="sidebar-progress">
          <div className="sidebar-progress-row">
            <span>仕分け進捗</span>
            <b>
              {triaged.toLocaleString()} / {total.toLocaleString()}
            </b>
          </div>
          <div className="meter" aria-hidden="true">
            <div className="meter-fill" style={{ width: `${progressPct}%` }} />
          </div>
          <div className="meter-labels">
            <span>解析 {analyzed.toLocaleString()} · 残り {remaining.toLocaleString()}</span>
            <span>{progressPct.toFixed(1)}%</span>
          </div>
        </div>

        <div className="sidebar-history">
          <div className="sidebar-history-head">
            <span>直前の判定</span>
            <button
              type="button"
              className="sidebar-history-undo"
              onClick={handleSidebarUndo}
              disabled={history.length === 0}
            >
              Ctrl+Z で戻す
            </button>
          </div>
          {history.length === 0 ? (
            <p className="sidebar-history-empty">まだ判定履歴はありません</p>
          ) : (
            <div className="sidebar-history-list">
              {history.slice(0, 5).map((entry) => (
                <div key={`${entry.id}-${entry.at}`} className="hist-row" title={entry.filename}>
                  <img src={api.thumbnailUrl(entry.id)} alt="" loading="lazy" />
                  <span className="hist-fn">{entry.filename}</span>
                  <span
                    className={`status-bead ${entry.action}`}
                    title={ACTION_DOT_LABEL[entry.action]}
                  />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <footer className="sidebar-foot">
        <Link to="/import" className="side-foot-block" title="クリックでフォルダ読込・スキャン画面を開く">
          <span className="side-foot-label">ライブラリ</span>
          <span className="side-foot-path">{stats.data?.root_path ?? '未設定（クリックで読込）'}</span>
        </Link>
        <div className="side-foot-row">
          <Link to="/settings" className="side-foot-block" title="クリックでゴミ箱フォルダ設定を開く">
            <span className="side-foot-label">ゴミ箱（退避先）</span>
            <span className="side-foot-path">{settings.data?.trash_folder ?? '既定'}</span>
          </Link>
          <button
            type="button"
            className="sidebar-icon-button"
            title="現在のライブラリの解析結果をリセット（未解析に戻す）"
            aria-label="Reset analysis"
            disabled={!stats.data?.root_path || resetAnalysis.isPending}
            onClick={handleResetAnalysis}
          >
            <ResetIcon size={15} />
          </button>
        </div>
      </footer>
    </aside>
  )
}
