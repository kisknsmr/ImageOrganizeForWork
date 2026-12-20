import { api } from '../../api/client'
import { QueryState } from '../QueryState'
import type { CrossEventVM } from './useCrossEvent'

function formatTimeSpan(startIso: string | null, endIso: string | null): string {
  if (!startIso) return '日時不明'
  const datePart = startIso.slice(0, 10)
  const st = startIso.slice(11, 16)
  const en = endIso ? endIso.slice(11, 16) : st
  return st === en ? `${datePart} ${st}` : `${datePart} ${st}〜${en}`
}

export function EventCardsStep({ vm }: { vm: CrossEventVM }) {
  const {
    minAnchorCount,
    setCheckedEvents,
    draftNames,
    setDraftNames,
    pullEnabled,
    setPullEnabled,
    excludedCompanions,
    setExcludedCompanions,
    activeFolder,
    previewQuery,
    events,
    getEventCompanionIds,
    isEventChecked,
    runApply,
    busy,
  } = vm
  return (
    <>
      {!activeFolder.trim() ? (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">深掘りする分類フォルダを選択してください</p>
            <p className="muted">
              先に「AI カテゴリー自動発見」で `_AI_ゴルフ` などを作成するか、上の「参照...」から既存のフォルダを選ぶと、日付・場所ごとのまとめ案と周辺写真のクロス候補を自動提案します。
            </p>
          </div>
        </div>
      ) : (
        <>
          <QueryState
            isLoading={previewQuery.isPending && !previewQuery.data}
            isError={previewQuery.isError}
            error={previewQuery.error}
            isEmpty={false}
            loadingMessage="撮影日時と GPS からイベントまとめ案を集計中..."
          />

          {previewQuery.data && previewQuery.data.sync_info.relinked > 0 && (
            <div className="ai-live-banner">
              <span className="muted">
                エクスプローラーで変更された {previewQuery.data.sync_info.relinked.toLocaleString()}{' '}
                件のパスを既存インデックスへ自動リリンクしました
              </span>
            </div>
          )}

          {!previewQuery.isPending && !previewQuery.isError && events.length === 0 && (
            <div className="state-card">
              <p className="state-text">
                対象フォルダ直下にイベント化できるまとまりが見つかりませんでした（直下ファイル{' '}
                {previewQuery.data?.anchor_total ?? 0} 枚 / 最小本体枚数 {minAnchorCount} 枚）。
              </p>
            </div>
          )}

          {events.length > 0 && (
            <>
              <div className="ai-live-banner">
                <span className="muted">
                  <b>{events.length}</b> 件のイベント候補を検出（対象本体{' '}
                  {previewQuery.data?.anchor_total.toLocaleString()} 枚
                  {(previewQuery.data?.singletons_count ?? 0) > 0
                    ? ` · 最小枚数未満 ${previewQuery.data?.singletons_count} 枚はそのまま保持`
                    : ''}
                  ）
                </span>
                <span className="muted" style={{ fontSize: 11.5 }}>
                  ※引き寄せ候補のサムネをクリックすると、その 1 枚だけ個別に除外／復帰できます
                </span>
              </div>

              <div className="ai-category-grid">
                {events.map((ev) => {
                  const checked = isEventChecked(ev)
                  const pullOn = pullEnabled[ev.id] ?? true
                  const activeCompIds = getEventCompanionIds(ev)
                  const nameVal = draftNames[ev.id] ?? ev.suggested_name
                  return (
                    <article
                      key={ev.id}
                      className={`card ai-cat-card cross-event-card ${checked ? 'selected' : ''}`}
                    >
                      <div className="ai-cat-head">
                        <label className="ai-cat-check">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={busy}
                            onChange={(e) =>
                              setCheckedEvents((prev) => ({ ...prev, [ev.id]: e.target.checked }))
                            }
                          />
                          <span className="ai-badge ai-badge-builtin">
                            {formatTimeSpan(ev.start_time, ev.end_time)}
                          </span>
                          {ev.place_name ? (
                            <span className="ai-badge ai-badge-custom">{ev.place_name}</span>
                          ) : ev.lat != null ? (
                            <span className="ai-badge ai-badge-cluster">GPS あり</span>
                          ) : null}
                        </label>
                        <span className="ai-cat-meta">
                          本体 <b>{ev.anchor_count}</b>
                          {activeCompIds.length > 0 ? ` ＋ 関連 ${activeCompIds.length}` : ''} 枚
                        </span>
                      </div>

                      <div className="ai-cat-name-row">
                        <input
                          type="text"
                          className="input ai-cat-name-input"
                          value={nameVal}
                          disabled={busy}
                          aria-label="イベントフォルダ名"
                          onChange={(e) =>
                            setDraftNames((prev) => ({ ...prev, [ev.id]: e.target.value }))
                          }
                        />
                        <button
                          type="button"
                          className="button secondary ai-cat-move-btn"
                          disabled={busy}
                          onClick={() => runApply([ev])}
                        >
                          まとめる
                        </button>
                      </div>

                      {/* 本体（アンカー）サムネイル */}
                      <div className="cross-section-label">
                        本体（{previewQuery.data?.theme_name}）: {ev.anchor_count} 枚
                      </div>
                      <div className="ai-cat-thumbs">
                        {ev.anchor_items.map((item) => (
                          <div
                            key={item.id}
                            className="ai-mini-thumb"
                            title={`${item.filename} (${item.taken_at})`}
                          >
                            <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                            {item.taken_at && <span className="ai-mini-score">{item.taken_at}</span>}
                          </div>
                        ))}
                        {ev.anchor_count > ev.anchor_items.length && (
                          <div className="ai-mini-more">
                            +{(ev.anchor_count - ev.anchor_items.length).toLocaleString()}
                          </div>
                        )}
                      </div>

                      {/* 同時間帯・近傍のクロス引き寄せ候補 */}
                      {ev.companion_count > 0 && (
                        <div className={`cross-companion-box ${pullOn ? '' : 'off'}`}>
                          <div className="cross-companion-head">
                            <label className="ai-check-item" style={{ fontSize: 12 }}>
                              <input
                                type="checkbox"
                                checked={pullOn}
                                disabled={busy}
                                onChange={(e) =>
                                  setPullEnabled((prev) => ({ ...prev, [ev.id]: e.target.checked }))
                                }
                              />
                              <span>
                                同時間帯の関連写真も一緒にまとめる（+{activeCompIds.length} 枚）
                              </span>
                            </label>
                            <div className="cross-source-pills">
                              {ev.companion_breakdown.slice(0, 4).map((b) => (
                                <span key={b.source} className="cross-source-pill">
                                  {b.source} {b.count}
                                </span>
                              ))}
                            </div>
                          </div>

                          {pullOn && (
                            <div className="ai-cat-thumbs">
                              {ev.companion_items.map((item) => {
                                const isExcl = excludedCompanions[item.id] === true
                                return (
                                  <button
                                    key={item.id}
                                    type="button"
                                    className={`ai-mini-thumb cross-comp-thumb ${isExcl ? 'excluded' : ''}`}
                                    title={`${item.source} / ${item.filename} (${item.taken_at}) — クリックで除外/復帰`}
                                    onClick={() =>
                                      setExcludedCompanions((prev) => ({
                                        ...prev,
                                        [item.id]: !prev[item.id],
                                      }))
                                    }
                                  >
                                    <img
                                      src={api.thumbnailUrl(item.id)}
                                      alt={item.filename}
                                      loading="lazy"
                                    />
                                    <span className="cross-comp-tag">{item.source}</span>
                                    {isExcl && <span className="cross-comp-excl">除外</span>}
                                  </button>
                                )
                              })}
                              {ev.companion_count > ev.companion_items.length && (
                                <div className="ai-mini-more">
                                  +{(ev.companion_count - ev.companion_items.length).toLocaleString()}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      )}
                    </article>
                  )
                })}
              </div>
            </>
          )}
        </>
      )}
    </>
  )
}
