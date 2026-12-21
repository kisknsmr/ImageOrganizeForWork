import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { ImportPanel } from '../components/ImportPanel'
import { NAV_ICON_MAP } from '../components/navIcons'
import { QueryState } from '../components/QueryState'

type StatTileProps = {
  label: string
  value: number | string
  hint?: string
}

function StatTile({ label, value, hint }: StatTileProps) {
  return (
    <article className="kpi-tile">
      <div className="kpi-tile-head">
        <p className="kpi-label">{label}</p>
        {hint && <span className="kpi-tile-hint">{hint}</span>}
      </div>
      <p className="stat-value">{typeof value === 'number' ? value.toLocaleString() : value}</p>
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
  const remaining = Math.max(0, total - triaged)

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
          最初に整理対象のフォルダを確認・選択し、取り込みや各整理機能へ進みます。件数はすべて現在の対象フォルダの集計です。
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
            <StatTile
              label="ローカル API"
              value={health.data?.ok ? '接続中' : '停止'}
              hint={`v${health.data?.version ?? '-'}`}
            />
          </div>

          <section aria-label="整理メニューへ進む">
            <div className="card-header" style={{ marginBottom: 10 }}>
              <h3 className="section-title">整理メニュー</h3>
              <span className="muted md-body-small">
                上の対象フォルダに対して実行したい作業を選んでください
              </span>
            </div>

            <div className="home-launch-grid">
              <Link to="/preprocess" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <ImportIcon size={18} />
                    種類別に分ける
                  </span>
                  <span className="launch-card-badge">前処理</span>
                </div>
                <p className="launch-card-desc">
                  元のサブフォルダ構成を保ったまま、画像（01 Pictures）・動画（02 Movies）・その他へ振り分けます。
                </p>
              </Link>

              <Link to="/ai-organize" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <AiIcon size={18} />
                    自動分類（AI）
                  </span>
                  <span className="launch-card-badge">カテゴリー・イベント</span>
                </div>
                <p className="launch-card-desc">
                  ローカル AI がゴルフ・食事などのテーマや日時・場所ごとのイベントを自動提案し、チェックした分だけ仕分けます。
                </p>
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
                  <span className="launch-card-badge">個別キャンセル</span>
                </div>
                <p className="launch-card-desc">
                  AI 分類後のフォルダを目視チェックし、想定と違う写真だけを 1 枚ずつ・またはカテゴリー単位で元の場所へ戻せます。
                </p>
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
                  <span className="launch-card-badge">ハードリンク</span>
                </div>
                <p className="launch-card-desc">
                  顔を自動グループ化し、名前を付けてチェックした人物だけを容量ゼロのハードリンクで人別フォルダ化します。
                </p>
              </Link>

              <Link to="/triage" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <TriageIcon size={18} />
                    判定（1枚ずつ）
                  </span>
                  <span className="launch-card-badge">
                    {remaining > 0 ? `残り ${remaining.toLocaleString()} 件` : '完了'}
                  </span>
                </div>
                <p className="launch-card-desc">
                  A / S / D キーで Keep・Discard・Skip を軽快に判定し、不要な写真をまとめてゴミ箱へ送ります。
                </p>
              </Link>

              <Link to="/gallery" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <GalleryIcon size={18} />
                    ギャラリー
                  </span>
                  <span className="launch-card-badge">{total.toLocaleString()} 件</span>
                </div>
                <p className="launch-card-desc">
                  一覧表示・ファイル名検索・ステータス絞り込みや、フォルダパネルへのドラッグ＆ドロップ移動を行えます。
                </p>
              </Link>

              <Link to="/cleanup" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <CleanupIcon size={18} />
                    掃除・品質チェック
                  </span>
                  <span className="launch-card-badge">重複・類似・ブレ</span>
                </div>
                <p className="launch-card-desc">
                  同一ファイル・連写の類似ショット・ピンボケ・低容量ファイルを抽出して不要ファイルを整理します。
                </p>
              </Link>

              <Link to="/trash" className="launch-card">
                <div className="launch-card-head">
                  <span className="launch-card-title">
                    <TrashIcon size={18} />
                    ゴミ箱・復元
                  </span>
                  <span className="launch-card-badge">
                    {trashed > 0 ? `${trashed.toLocaleString()} 件` : '空'}
                  </span>
                </div>
                <p className="launch-card-desc">
                  退避した不要ファイルの一覧確認・元フォルダへの復元・保持期間後の完全削除を行います。
                </p>
              </Link>
            </div>
          </section>
        </>
      )}
    </section>
  )
}
