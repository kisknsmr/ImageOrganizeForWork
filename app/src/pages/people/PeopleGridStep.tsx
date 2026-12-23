import { useState } from 'react'
import { api } from '../../api/client'
import { usePhotoPreview } from '../../components/photoPreviewStore'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import { Thumb } from '../../components/Thumb'
import type { PreviewTarget } from '../../types'
import type { PeopleVM } from './usePeople'

/** 一度に出す人数。数百人をまとめて出すと、画面が出るまで数秒かかる */
const PEOPLE_STEP = 60

export function PeopleGridStep({ vm }: { vm: PeopleVM }) {
  const { activeItem, openPreview } = usePhotoPreview()
  const [shownCount, setShownCount] = useState(PEOPLE_STEP)
  const {
    minFaces,
    selectedIds,
    setSelectedIds,
    exportingPersonIds,
    draftNames,
    setDraftNames,
    caps,
    peopleQuery,
    isFaceScanning,
    isPeopleExporting,
    isPaused,
    renameMutation,
    ignoreMutation,
    exportMutation,
    people,
    prefix,
    destRoot,
    scannedCount,
    totalCount,
    totalFaces,
    runExport,
    busy,
  } = vm
  return (
    <>
      {caps.isPending && !caps.data && !peopleQuery.data ? (
        <QueryState
          isLoading
          isError={false}
          error={null}
          isEmpty={false}
          loadingMessage="顔スキャン状況を確認中..."
        />
      ) : totalFaces === 0 && !isFaceScanning ? (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">まだ顔スキャンが実行されていません</p>
            <p className="muted">
              上の「顔スキャンを開始」を押すと、写真内の顔を検出して人物ごとに自動グループ化します（途中で一時停止しても、スキャン済みの分からすぐ確認できます）。
            </p>
          </div>
        </div>
      ) : isFaceScanning && !isPaused && people.length === 0 ? (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">顔スキャンを実行中です...</p>
            <p className="muted">
              スキャンが完了（または一時停止）すると自動で同一人物ごとにグループ化され、ここに人物一覧が表示されます。
            </p>
          </div>
        </div>
      ) : (
        <>
          <QueryState
            isLoading={peopleQuery.isPending && !peopleQuery.data}
            isError={peopleQuery.isError}
            error={peopleQuery.error}
            isEmpty={false}
            loadingMessage="人物グループを読み込み中..."
          />

          {isFaceScanning && !isPaused && people.length > 0 && (
            <div className="ai-live-banner">
              <span className="muted">
                顔スキャン継続中（{scannedCount.toLocaleString()} / {totalCount.toLocaleString()} 件）— チラつき防止のため一覧は固定表示中です
              </span>
            </div>
          )}

          {!peopleQuery.isPending && !peopleQuery.isError && people.length === 0 && (
            <div className="state-card">
              <p className="state-text">
                現在の条件（最小登場数 {minFaces} 枚）に一致する人物グループがありません。最小登場数を下げるか「再グルーピング」を試してください。
              </p>
            </div>
          )}

          {people.length > 0 && (
            <div className="ai-category-grid">
              {people.slice(0, shownCount).map((person) => {
                const checked = selectedIds[person.id] === true
                const isExportingThis =
                  (isPeopleExporting || exportMutation.isPending) &&
                  exportingPersonIds.includes(person.id)
                const draft = draftNames[person.id] ?? person.name
                const dirty = draft.trim() !== '' && draft.trim() !== person.name
                return (
                  <article
                    key={person.id}
                    className={`card ai-cat-card person-card ${checked ? 'selected' : ''} ${isExportingThis ? 'moving' : ''} ${person.ignored ? 'person-ignored' : ''}`}
                  >
                    <div className="person-top">
                      <label className="person-avatar-wrap" title="チェックして出力または統合対象にする">
                        <input
                          type="checkbox"
                          className="person-check"
                          checked={checked}
                          disabled={busy}
                          onChange={(e) =>
                            setSelectedIds((prev) => ({ ...prev, [person.id]: e.target.checked }))
                          }
                        />
                        {person.representative_face_id != null ? (
                          <img
                            className="person-avatar"
                            src={api.faceAvatarUrl(person.representative_face_id, 192)}
                            alt={person.name}
                            loading="lazy"
                          />
                        ) : (
                          <span className="person-avatar person-avatar-fallback">?</span>
                        )}
                      </label>

                      <div className="person-info">
                        <div className="person-badges">
                          <span
                            className={`ai-badge ${person.is_named ? 'ai-badge-custom' : 'ai-badge-builtin'}`}
                          >
                            {person.ignored ? '非表示' : person.is_named ? '名前設定済' : '自動グループ'}
                          </span>
                          <span className="ai-cat-meta">
                            <b>{person.photo_count.toLocaleString()}</b> 枚
                          </span>
                        </div>

                        <div className={`ai-cat-name-row ${dirty ? '' : 'no-action'}`}>
                          <span className="ai-prefix-pill" title="人物フォルダ識別記号">
                            {prefix}
                          </span>
                          <input
                            type="text"
                            className="input ai-cat-name-input"
                            value={draft}
                            disabled={busy}
                            aria-label="人物名"
                            onChange={(e) =>
                              setDraftNames((prev) => ({ ...prev, [person.id]: e.target.value }))
                            }
                            onKeyDown={(e) => {
                              if (e.key === 'Enter' && dirty) {
                                renameMutation.mutate({ id: person.id, name: draft.trim() })
                              }
                            }}
                          />
                          {dirty && (
                            <button
                              type="button"
                              className="button ai-cat-move-btn"
                              disabled={renameMutation.isPending}
                              onClick={() =>
                                renameMutation.mutate({ id: person.id, name: draft.trim() })
                              }
                            >
                              保存
                            </button>
                          )}
                        </div>

                        <div className="person-actions">
                          <button
                            type="button"
                            className="button secondary person-act-btn"
                            disabled={busy || !destRoot.trim()}
                            onClick={() => runExport([person])}
                          >
                            {isExportingThis ? (
                              <>
                                <Spinner size={12} inline /> 出力中
                              </>
                            ) : (
                              'この人だけ出力'
                            )}
                          </button>
                          <button
                            type="button"
                            className="button ghost person-act-btn"
                            disabled={busy}
                            onClick={() =>
                              ignoreMutation.mutate({ id: person.id, ignored: !person.ignored })
                            }
                          >
                            {person.ignored ? '表示に戻す' : '通行人として非表示'}
                          </button>
                        </div>
                      </div>
                    </div>

                    {(() => {
                      const hasMore = person.photo_count > 8
                      const shown = person.items.slice(0, hasMore ? 7 : 8)
                      const remain = person.photo_count - shown.length
                      const emptyCount = Math.max(0, 8 - shown.length - (remain > 0 ? 1 : 0))
                      const previewList: PreviewTarget[] = person.items.map((it) => ({
                        id: it.id,
                        filename: it.filename,
                        path: it.path,
                        contextLabel: `${prefix}${draft}`,
                      }))
                      return (
                        <div className="ai-cat-thumbs">
                          {shown.map((item, idx) => (
                            <button
                              key={item.id}
                              type="button"
                              className={`ai-mini-thumb ai-mini-thumb-btn ${activeItem?.id === item.id ? 'is-previewing' : ''}`}
                              title={`${item.filename} — クリックで右ペインに表示`}
                              onClick={() =>
                                openPreview(previewList[idx], {
                                  items: previewList,
                                  groupTitle: `${prefix}${draft}（${person.photo_count.toLocaleString()} 枚）`,
                                })
                              }
                            >
                              <Thumb id={item.id} alt={item.filename} compact />
                            </button>
                          ))}
                          {remain > 0 && (
                            <div className="ai-mini-more">+{remain.toLocaleString()}</div>
                          )}
                          {Array.from({ length: emptyCount }).map((_, idx) => (
                            <div key={`empty-${idx}`} className="ai-mini-empty" aria-hidden="true" />
                          ))}
                        </div>
                      )
                    })()}
                  </article>
                )
              })}
            </div>
          )}
          {people.length > shownCount && (
            <button
              type="button"
              className="button secondary show-more"
              onClick={() => setShownCount((n) => n + PEOPLE_STEP)}
            >
              もっと見る（あと {(people.length - shownCount).toLocaleString()} 人）
            </button>
          )}
        </>
      )}
    </>
  )
}
