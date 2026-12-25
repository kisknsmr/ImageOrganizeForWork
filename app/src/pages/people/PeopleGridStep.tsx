import { useState } from 'react'
import { api } from '../../api/client'
import { CardListBar } from '../../components/CardListBar'
import { MiniThumbs } from '../../components/MiniThumbs'
import { usePhotoPreview } from '../../components/photoPreviewStore'
import { PickBox } from '../../components/PickBox'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import { toFlags, useRangeSelect } from '../../hooks/useRangeSelect'
import { useViewMode } from '../../hooks/useViewMode'
import type { PeopleVM } from './usePeople'

/** 一度に出す人数。数百人をまとめて出すと、画面が出るまで数秒かかる */
const PEOPLE_STEP = 60

export function PeopleGridStep({ vm }: { vm: PeopleVM }) {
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
  const view = useViewMode('people')
  const { openPreview } = usePhotoPreview()
  const order = people.map((person) => person.id)
  const range = useRangeSelect(
    order,
    order.filter((id) => selectedIds[id] === true),
    (ids) => setSelectedIds((prev) => ({ ...prev, ...toFlags(order, ids) })),
  )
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
            <CardListBar view={view}>{people.length.toLocaleString()} 人</CardListBar>
          )}
          {people.length > 0 && (
            <div className={view.mode === 'grid' ? 'ai-category-grid' : 'card-rows'}>
              {people.slice(0, shownCount).map((person) => {
                const checked = selectedIds[person.id] === true
                const isExportingThis =
                  (isPeopleExporting || exportMutation.isPending) &&
                  exportingPersonIds.includes(person.id)
                const draft = draftNames[person.id] ?? person.name
                const dirty = draft.trim() !== '' && draft.trim() !== person.name
                const targets = person.items.map((it) => ({
                  id: it.id,
                  filename: it.filename,
                  path: it.path,
                  contextLabel: `${prefix}${draft}`,
                }))
                const foldered = person.foldered_file_ids.length
                const photoTotal = person.photo_count + foldered
                const groupTitle = `${prefix}${draft}（${photoTotal.toLocaleString()} 枚）`
                // 顔の元になった写真。手元に無ければ、先頭の写真を出す
                const facePhoto =
                  targets[person.items.findIndex((it) => it.face_id === person.representative_face_id)] ??
                  targets[0]
                return (
                  <article
                    key={person.id}
                    className={`card ai-cat-card person-card ${checked ? 'selected' : ''} ${isExportingThis ? 'moving' : ''} ${person.ignored ? 'person-ignored' : ''}`}
                  >
                    <div className="person-top">
                      <PickBox
                        checked={checked}
                        label={person.name}
                        disabled={busy}
                        onPick={(shift) => range.pick(person.id, shift)}
                      />
                      <button
                        type="button"
                        className="person-avatar-wrap"
                        title="押すと、この顔の写真を右に大きく出します"
                        disabled={!facePhoto}
                        onClick={() => openPreview(facePhoto, { items: targets, groupTitle })}
                      >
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
                      </button>

                      <div className="person-info">
                        <div className="person-badges">
                          <span
                            className={`ai-badge ${person.kept ? 'ai-badge-custom' : 'ai-badge-builtin'}`}
                            title={person.kept ? '再グルーピングしても、この人はそのまま残ります' : undefined}
                          >
                            {person.ignored
                              ? '非表示'
                              : person.is_named
                                ? '名前設定済'
                                : person.kept
                                  ? '確定ずみ'
                                  : '自動グループ'}
                          </span>
                          <span className="ai-cat-meta">
                            <b>{photoTotal.toLocaleString()}</b> 枚
                            {foldered > 0 && `（移動ずみ ${foldered.toLocaleString()}）`}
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
                            disabled={busy || !destRoot.trim() || person.photo_count === 0}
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

                    <MiniThumbs
                      targets={targets}
                      total={photoTotal}
                      allIds={[...person.file_ids, ...person.foldered_file_ids]}
                      slots={view.mode === 'grid' ? 8 : 4}
                      groupTitle={groupTitle}
                    />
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
