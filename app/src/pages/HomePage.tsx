import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { ImportPanel } from '../components/ImportPanel'
import { NAV_ICON_MAP } from '../components/navIcons'
import { QueryState } from '../components/QueryState'

type StatTileProps = {
  label: string
  value: number
}

function StatTile({ label, value }: StatTileProps) {
  return (
    <article className="kpi-tile">
      <div className="kpi-tile-head">
        <p className="kpi-label">{label}</p>
      </div>
      <p className="stat-value">{value.toLocaleString()}</p>
    </article>
  )
}

export function HomePage() {
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 3000 })
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 3000 })
  const hasError = stats.isError || health.isError
  const ready = !stats.isPending && !health.isPending && !hasError

  const total = stats.data?.total ?? 0
  const analyzed = stats.data?.analyzed ?? 0
  const triaged = stats.data?.triaged ?? 0
  const unprocessed = stats.data?.unprocessed ?? 0
  const trashed = stats.data?.trashed ?? 0

  const ImportIcon = NAV_ICON_MAP.import
  const AiIcon = NAV_ICON_MAP.ai
  const TriageIcon = NAV_ICON_MAP.manual
  const GalleryIcon = NAV_ICON_MAP.gallery
  const CleanupIcon = NAV_ICON_MAP.cleanup
  const TrashIcon = NAV_ICON_MAP.trash

  return (
    <section className="page">
      <header className="page-header">
        <h2>ホーム（対象フォルダ）</h2>
        <p className="page-subtitle">
          整理したいフォルダを選んで写真を取り込み、下のメニューから作業を始めます。
        </p>
      </header>

      <ImportPanel />

      <QueryState
        isLoading={stats.isPending || health.isPending}
        isError={hasError}
        error={stats.error ?? health.error}
        isEmpty={false}
        loadingMessage="ライブラリ状況を読み込み中..."
      />

      {ready && (
        <>
          <div className="kpi-grid" aria-label="ライブラリ集計">
            <StatTile label="登録ファイル" value={total} />
            <StatTile label="重複・ブレ解析済" value={analyzed} />
            <StatTile label="判定済み" value={triaged} />
            <StatTile label="未解析" value={unprocessed} />
            <StatTile label="ゴミ箱" value={trashed} />
          </div>

          <section aria-label="整理メニューへ進む">
            <div className="card-header" style={{ marginBottom: 10 }}>
              <h3 className="section-title">整理メニュー</h3>
              <span className="muted md-body-small">やりたい作業を選んでください</span>
            </div>

            <div className="home-launch-grid">
              <Link to="/preprocess" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <ImportIcon size={18} />
                    種類別に分ける
                  </span>
                </div>
                <p className="launch-card-desc">写真・動画・その他を別フォルダに分けます。</p>
              </Link>

              <Link to="/ai-organize" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <AiIcon size={18} />
                    自動分類（AI）
                  </span>
                </div>
                <p className="launch-card-desc">AI が写真の内容を見て自動で分けます。</p>
              </Link>

              <Link to="/ai-review" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <svg
                      width="18"
                      height="18"
                      viewBox="0 0 16 16"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h3l1.4 1.6H12.5A1.5 1.5 0 0 1 14 6.1v5.4a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 2 11.5v-7Z" />
                      <path d="m5.8 9.2 1.5 1.5 3-3.1" />
                    </svg>
                    分類確認
                  </span>
                </div>
                <p className="launch-card-desc">AI の分類を見直し、違う写真を戻します。</p>
              </Link>

              <Link to="/people" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <svg
                      width="18"
                      height="18"
                      viewBox="0 0 16 16"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <circle cx="8" cy="5.5" r="2.8" />
                      <path d="M2.8 14c.6-2.7 2.6-4.2 5.2-4.2s4.6 1.5 5.2 4.2" />
                    </svg>
                    人物（顔認識）
                  </span>
                </div>
                <p className="launch-card-desc">顔で人物ごとにまとめ、フォルダを作ります。</p>
              </Link>

              <Link to="/triage" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <TriageIcon size={18} />
                    判定（1枚ずつ）
                  </span>
                </div>
                <p className="launch-card-desc">1 枚ずつ見て、残すか捨てるかを決めます。</p>
              </Link>

              <Link to="/gallery" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <GalleryIcon size={18} />
                    ギャラリー
                  </span>
                </div>
                <p className="launch-card-desc">写真を一覧で見て、探したり移動したりします。</p>
              </Link>

              <Link to="/cleanup" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <CleanupIcon size={18} />
                    掃除・品質チェック
                  </span>
                </div>
                <p className="launch-card-desc">重複やピンボケの写真を見つけて片付けます。</p>
              </Link>

              <Link to="/trash" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <TrashIcon size={18} />
                    ゴミ箱・復元
                  </span>
                </div>
                <p className="launch-card-desc">捨てた写真を元に戻すか、完全に消します。</p>
              </Link>
            </div>
          </section>
        </>
      )}
    </section>
  )
}
