import { api } from '../../api/client'
import type { PreviewTarget } from '../../types'
import { usePhotoPreview } from '../photoPreviewStore'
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
  const { activeItem, openPreview } = usePhotoPreview()
  const {
    minAnchorCount,
    hideNoCompanion,
    setHideNoCompanion,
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
    visibleEvents,
    hiddenNoCompanionCount,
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
            <p className="section-title">深掘りするフォルダを選択してください</p>
            <p className="muted">
              AI 分類済みフォルダ（`_AI_ゴルフ` など）でも AI 未分類の通常フォルダでも選択できます。上のチップまたは「参照...」からフォルダを選ぶと、日付・場所ごとのイベントと前後時間帯の周辺写真（AI 未分類を含む）を自動提案します。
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

          {!previewQuery.isPending && !previewQuery.isError && events.length > 0 && visibleEvents.length === 0 && (
            <div className="state-card">
              <div className="triage-empty-body">
                <p className="section-title">追加候補のあるイベントが見つかりませんでした</p>
                <p className="muted">
                  全 {events.length} 件のイベントは、現在の条件（前後幅・GPS 距離・引き寄せ対象）では追加候補が 0 枚のため非表示になっています。
                </p>
                {hideNoCompanion && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setHideNoCompanion(false)}
                  >
                    すべてのイベント（{events.length} 件）を表示する
                  </button>
                )}
              </div>
            </div>
          )}

          {visibleEvents.length > 0 && (
            <>
              <div className="ai-live-banner">
                <span className="muted">
                  <b>{visibleEvents.length}</b> 件のイベントを表示
                  {hiddenNoCompanionCount > 0 ? `（全 ${events.length} 件中 · 追加候補なし ${hiddenNoCompanionCount} 件を非表示）` : ''}
                  （対象本体 {previewQuery.data?.anchor_total.toLocaleString()} 枚
                  {(previewQuery.data?.singletons_count ?? 0) > 0
                    ? ` · 最小枚数未満 ${previewQuery.data?.singletons_count} 枚はそのまま保持`
                    : ''}
                  ）
                </span>
                <span className="muted" style={{ fontSize: 11.5 }}>
                  ※写真クリックで右ペインに詳細プレビュー · 追加候補の右上 × ボタンで個別に除外／復帰できます
                </span>
              </div>

              <div className="ai-category-grid">
                {visibleEvents.map((ev) => {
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

                      <div className="ai-cat-name-row no-prefix">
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

                      {/* 本体（アンカー）サムネイル：固定 4 スロット（1行）で高さを揃える */}
                      <div className="cross-section-label">
                        本体（{previewQuery.data?.theme_name}）: {ev.anchor_count} 枚
                      </div>
                      {(() => {
                        const hasMore = ev.anchor_count > 4
                        const shown = ev.anchor_items.slice(0, hasMore ? 3 : 4)
                        const remain = ev.anchor_count - shown.length
                        const emptyCount = Math.max(0, 4 - shown.length - (remain > 0 ? 1 : 0))
                        const anchorTargets: PreviewTarget[] = ev.anchor_items.map((it) => ({
                          id: it.id,
                          filename: it.filename,
                          path: it.path,
                          contextLabel: nameVal,
                          contextBadge: it.taken_at || undefined,
                        }))
                        return (
                          <div className="ai-cat-thumbs">
                            {shown.map((item, idx) => (
                              <button
                                key={item.id}
                                type="button"
                                className={`ai-mini-thumb ai-mini-thumb-btn ${activeItem?.id === item.id ? 'is-previewing' : ''}`}
                                title={`${item.filename} (${item.taken_at}) — クリックで右ペインに表示`}
                                onClick={() =>
                                  openPreview(anchorTargets[idx], {
                                    items: anchorTargets,
                                    groupTitle: `${nameVal}（本体 ${ev.anchor_count} 枚）`,
                                  })
                                }
                              >
                                <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                                {item.taken_at && <span className="ai-mini-score">{item.taken_at}</span>}
                              </button>
                            ))}
                            {remain > 0 && (
                              <div className="ai-mini-more">+{remain.toLocaleString()}</div>
                            )}
                            {Array.from({ length: emptyCount }).map((_, idx) => (
                              <div key={`anc-empty-${idx}`} className="ai-mini-empty" aria-hidden="true" />
                            ))}
                          </div>
                        )
                      })()}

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

                          {pullOn && (() => {
                            const compTargets: PreviewTarget[] = ev.companion_items.map((it) => ({
                              id: it.id,
                              filename: it.filename,
                              path: it.path,
                              contextLabel: `${nameVal} · 関連`,
                              contextBadge: it.source,
                            }))
                            return (
                              <div className="ai-cat-thumbs">
                                {ev.companion_items.map((item, idx) => {
                                  const isExcl = excludedCompanions[item.id] === true
                                  return (
                                    <div key={item.id} className="cross-comp-wrap">
                                      <button
                                        type="button"
                                        className={`ai-mini-thumb ai-mini-thumb-btn cross-comp-thumb ${isExcl ? 'excluded' : ''} ${activeItem?.id === item.id ? 'is-previewing' : ''}`}
                                        title={`${item.source} / ${item.filename} (${item.taken_at}) — クリックで右ペインに表示`}
                                        onClick={() =>
                                          openPreview(compTargets[idx], {
                                            items: compTargets,
                                            groupTitle: `${nameVal} · 関連写真（${ev.companion_count} 枚）`,
                                          })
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
                                      <button
                                        type="button"
                                        className="cross-comp-toggle"
                                        title={isExcl ? '引き寄せ対象へ復帰' : 'この 1 枚を引き寄せから除外'}
                                        aria-label={isExcl ? '復帰' : '除外'}
                                        onClick={(e) => {
                                          e.stopPropagation()
                                          setExcludedCompanions((prev) => ({
                                            ...prev,
                                            [item.id]: !prev[item.id],
                                          }))
                                        }}
                                      >
                                        {isExcl ? '↩' : '×'}
                                      </button>
                                    </div>
                                  )
                                })}
                                {ev.companion_count > ev.companion_items.length && (
                                  <div className="ai-mini-more">
                                    +{(ev.companion_count - ev.companion_items.length).toLocaleString()}
                                  </div>
                                )}
                              </div>
                            )
                          })()}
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
