import { Link } from 'react-router-dom'
import { api } from '../../api/client'
import { QueryState } from '../../components/QueryState'
import type { TriageAction } from '../../components/triageHistoryStore'
import type { TriageVM } from './useTriage'

const ACTION_LABEL: Record<TriageAction, string> = {
  keep: 'KEEP',
  discard: 'DISCARD',
  skip: 'SKIP',
}

function formatBytes(bytes: number | undefined): string {
  if (!bytes || bytes <= 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDate(mtime: number | undefined): string {
  if (!mtime) return '—'
  const d = new Date(mtime * 1000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}/${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function TriageStage({ vm }: { vm: TriageVM }) {
  const {
    activeStamp,
    zoomed,
    setZoomed,
    next,
    current,
    currentInfo,
    remainingTotal,
    totalCount,
    triagedCount,
    onDragStart,
    dimensions,
  } = vm
  return (
    <>
      <article className="triage-stage">
        <QueryState
          isLoading={next.isPending}
          isError={next.isError}
          error={next.error}
          isEmpty={false}
          loadingMessage="ライトテーブルへ次の画像を読み込み中..."
        />

        {!next.isPending && !next.isError && !current && (
          <div className="state-card triage-empty">
            <div className="triage-empty-body">
              <p className="section-title">
                {totalCount === 0
                  ? 'まだライブラリが読み込まれていません'
                  : '未判定の写真はすべて完了しました'}
              </p>
              <p className="muted">
                {totalCount === 0
                  ? 'ホーム（対象フォルダ）または画面上部の「変更」から対象フォルダを取り込んでください。'
                  : 'ギャラリーや掃除・品質メニューで最終確認・ゴミ箱整理を進められます。'}
              </p>
              <div className="row" style={{ justifyContent: 'center', marginTop: 8 }}>
                {totalCount === 0 ? (
                  <Link to="/import" className="button">
                    フォルダを取り込む
                  </Link>
                ) : (
                  <Link to="/gallery" className="button secondary">
                    ギャラリーを見る
                  </Link>
                )}
              </div>
            </div>
          </div>
        )}

        {current ? (
          <>
            <header className="stage-head">
              <div className="stage-head-info">
                <div className="stage-head-fname" title={current.filename}>
                  {current.filename}
                </div>
                <div className="stage-head-path" title={current.path}>
                  {current.path}
                </div>
              </div>
              <div className="stage-head-metrics">
                {typeof current.quality_score === 'number' && (
                  <span className="status-chip">
                    品質 <b>{current.quality_score.toFixed(2)}</b>
                  </span>
                )}
                {typeof current.blur_score === 'number' && (
                  <span className="status-chip">
                    くっきり度 <b>{Math.round(current.blur_score)}</b>
                  </span>
                )}
                <span className="stage-counter">
                  <b>{(triagedCount + 1).toLocaleString()}</b> 枚目 / 残り{' '}
                  <span>{remainingTotal.toLocaleString()}</span>
                </span>
              </div>
            </header>

            <div className={`light-table ${zoomed ? 'is-zoomed' : ''}`}>
              <div className="light-table-glow" aria-hidden="true" />
              <div className="photo-frame">
                <img
                  className={`triage-image ${zoomed ? 'zoomed' : ''}`}
                  src={api.previewUrl(current.id)}
                  alt={current.filename}
                  draggable={!zoomed}
                  onDragStart={onDragStart(current.id)}
                  onDoubleClick={() => setZoomed((z) => !z)}
                  title="ダブルクリックまたは Space 長押しで拡大 / フォルダパネルへドラッグ移動可"
                />
                {activeStamp && (
                  <span className={`triage-stamp ${activeStamp}`}>
                    {ACTION_LABEL[activeStamp]}
                  </span>
                )}
              </div>
            </div>

            <div className="photo-meta">
              <span>
                更新 <b>{formatDate(currentInfo.data?.mtime ?? current.mtime)}</b>
              </span>
              <span>
                サイズ <b>{formatBytes(currentInfo.data?.size ?? current.size)}</b>
                {dimensions ? ` · ${dimensions}` : ''}
              </span>
              <span>
                形式 <b>{(current.extension || current.content_type || '—').toUpperCase()}</b>
              </span>
              <span>Space 長押し / ダブルクリックで拡大確認</span>
            </div>
          </>
        ) : null}
      </article>
    </>
  )
}
