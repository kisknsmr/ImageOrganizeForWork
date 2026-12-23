import { CardListBar } from '../../components/CardListBar'
import { MorePhotos } from '../../components/GroupViewer'
import { MiniThumbs } from '../../components/MiniThumbs'
import { usePhotoPreview } from '../../components/photoPreviewStore'
import { Thumb } from '../../components/Thumb'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import { toFlags, useRangeSelect, withShift } from '../../hooks/useRangeSelect'
import { useViewMode } from '../../hooks/useViewMode'
import type { AiDiscoveredCategory, PreviewTarget } from '../../types'
import type { AiOrganizeVM } from './useAiOrganize'

const SOURCE_BADGE: Record<AiDiscoveredCategory['source'], { label: string; cls: string }> = {
  builtin: { label: '自動発見', cls: 'ai-badge-builtin' },
  custom: { label: 'カスタム', cls: 'ai-badge-custom' },
  cluster: { label: '未知グループ（命名可）', cls: 'ai-badge-cluster' },
}


export function CategoryGridStep({ vm }: { vm: AiOrganizeVM }) {
  const { activeItem, openPreview } = usePhotoPreview()
  const {
    minScore,
    minCategoryCount,
    aiNames,
    setAiNames,
    setAiIncluded,
    movingCatIds,
    aiCaps,
    embeddedCount,
    totalFiles,
    isAiEmbedding,
    isAiMoving,
    isPaused,
    discover,
    aiApply,
    categories,
    aiPrefix,
    withAiPrefix,
    isAiIncluded,
    aiDestRoot,
    runAiApply,
    busy,
  } = vm
  const view = useViewMode('ai-categories')
  const order = categories.map((cat) => cat.id)
  const range = useRangeSelect(
    order,
    categories.filter(isAiIncluded).map((cat) => cat.id),
    (ids) => setAiIncluded((prev) => ({ ...prev, ...toFlags(order, ids) })),
  )
  return (
    <>
      {aiCaps.isPending && !aiCaps.data ? (
        <QueryState
          isLoading
          isError={false}
          error={null}
          isEmpty={false}
          loadingMessage="AI 解析状況を確認中..."
        />
      ) : embeddedCount === 0 && !isAiEmbedding ? (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">まだ AI 特徴解析が実行されていません</p>
            <p className="muted">
              上の「AI 特徴解析を開始」を押すと、AMD GPU（DirectML）で写真の内容を高速解析し、ゴルフ・食事などの多いカテゴリーを自動で発見します。
            </p>
          </div>
        </div>
      ) : isAiEmbedding && !isPaused && categories.length === 0 ? (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">AI 特徴解析を実行中です...</p>
            <p className="muted">
              解析が完了または一時停止すると、自動発見されたカテゴリー一覧がここに表示されます（解析中のチラつきを防ぐため一覧更新を抑止しています）。
            </p>
            {embeddedCount > 0 && (
              <button
                type="button"
                className="button ghost"
                onClick={() => discover.refetch()}
                disabled={discover.isFetching}
              >
                ここまでの {embeddedCount.toLocaleString()} 件で今すぐ仮集計する
              </button>
            )}
          </div>
        </div>
      ) : (
        <>
          <QueryState
            isLoading={discover.isPending && !discover.data}
            isError={discover.isError}
            error={discover.error}
            isEmpty={false}
            loadingMessage="カテゴリーフォルダ候補を自動集計中..."
          />

          {isAiEmbedding && !isPaused && categories.length > 0 && (
            <div className="ai-live-banner">
              <span className="muted">
                解析継続中（{embeddedCount.toLocaleString()} / {totalFiles.toLocaleString()} 件）— チラつき防止のため一覧は固定表示中です
              </span>
              <button
                type="button"
                className="button ghost"
                style={{ height: 30, padding: '0 12px', fontSize: 12 }}
                onClick={() => discover.refetch()}
                disabled={discover.isFetching}
              >
                {discover.isFetching ? <Spinner size={12} inline /> : null}
                最新状態で更新
              </button>
            </div>
          )}

          {!discover.isPending && !discover.isError && categories.length === 0 && (
            <div className="state-card">
              <p className="state-text">
                現在のしきい値（{minScore.toFixed(2)}）・最小枚数（{minCategoryCount} 枚）に該当するカテゴリーがありません。しきい値を少し下げるか最小枚数を減らしてみてください。
              </p>
            </div>
          )}

          {categories.length > 0 && (
            <CardListBar view={view}>{categories.length.toLocaleString()} 個のフォルダ候補</CardListBar>
          )}
          {categories.length > 0 && (
            <div className={view.mode === 'grid' ? 'ai-category-grid' : 'card-rows'}>
              {categories.map((cat) => {
                const checked = isAiIncluded(cat)
                const isMovingThis =
                  (isAiMoving || aiApply.isPending) && movingCatIds.includes(cat.id)
                const badge = SOURCE_BADGE[cat.source]
                const displayName = aiNames[cat.id] ?? cat.name
                return (
                  <article
                    key={cat.id}
                    className={`card ai-cat-card ${checked ? 'selected' : ''} ${isMovingThis ? 'moving' : ''}`}
                  >
                    <div className="ai-cat-head">
                      <label className="ai-cat-check">
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={busy}
                          onChange={(e) => range.pick(cat.id, withShift(e))}
                        />
                        <span className={`ai-badge ${badge.cls}`}>{badge.label}</span>
                      </label>
                      <span className="ai-cat-meta">
                        <b>{cat.count.toLocaleString()}</b> 枚 · 信頼度 {cat.avg_score.toFixed(2)}
                      </span>
                    </div>

                    <div className="ai-cat-name-row">
                      <span className="ai-prefix-pill" title="AI 分類フォルダ識別記号（次回走査で自動除外）">
                        {aiPrefix}
                      </span>
                      <input
                        type="text"
                        className="input ai-cat-name-input"
                        value={displayName}
                        disabled={busy}
                        aria-label="作成するフォルダ名"
                        onChange={(e) =>
                          setAiNames((prev) => ({ ...prev, [cat.id]: e.target.value }))
                        }
                      />
                      <button
                        type="button"
                        className="button secondary ai-cat-move-btn"
                        disabled={busy || !aiDestRoot.trim()}
                        title={`このカテゴリーの ${cat.count} 枚だけを「${withAiPrefix(displayName)}」フォルダへ移動`}
                        onClick={() => runAiApply([cat])}
                      >
                        {isMovingThis ? (
                          <>
                            <Spinner size={12} inline /> 移動中
                          </>
                        ) : (
                          '移動'
                        )}
                      </button>
                    </div>

                    <MiniThumbs
                      targets={cat.items.map((it) => ({
                        id: it.id,
                        filename: it.filename,
                        path: it.path,
                        contextLabel: `${aiPrefix}${displayName}`,
                        contextBadge: `スコア ${it.score.toFixed(2)}`,
                      }))}
                      total={cat.count}
                      allIds={cat.file_ids}
                      slots={view.mode === 'grid' ? 8 : 5}
                      groupTitle={`${aiPrefix}${displayName}（${cat.count.toLocaleString()} 枚）`}
                      corner={(idx) => cat.items[idx].score.toFixed(2)}
                    />
                  </article>
                )
              })}
            </div>
          )}

          {discover.data && discover.data.unclassified_count > 0 && (
            <article className="card ai-unclassified-card">
              <div className="card-header">
                <h3>
                  未分類（しきい値未満・少数テーマ）:{' '}
                  {discover.data.unclassified_count.toLocaleString()} 枚
                </h3>
                <span className="muted" style={{ fontSize: 12 }}>
                  しきい値を下げるか、独自カテゴリーを追加するとここから拾い上げられます
                </span>
              </div>
              {(() => {
                const unclsList: PreviewTarget[] = discover.data.unclassified_items.map((it) => ({
                  id: it.id,
                  filename: it.filename,
                  path: it.path,
                  contextLabel: '未分類',
                  contextBadge: `スコア ${it.score.toFixed(2)}`,
                }))
                return (
                  <div className="ai-cat-thumbs wide-strip">
                    {discover.data.unclassified_items.map((item, idx) => (
                      <button
                        key={item.id}
                        type="button"
                        className={`ai-mini-thumb ai-mini-thumb-btn ${activeItem?.id === item.id ? 'is-previewing' : ''}`}
                        title={`${item.filename} — クリックで右ペインに表示`}
                        onClick={() =>
                          openPreview(unclsList[idx], {
                            items: unclsList,
                            groupTitle: `未分類（${discover.data!.unclassified_count.toLocaleString()} 枚）`,
                          })
                        }
                      >
                        <Thumb id={item.id} alt={item.filename} compact />
                        <span className="ai-mini-score">{item.score.toFixed(2)}</span>
                      </button>
                    ))}
                    {discover.data.unclassified_count > unclsList.length && (
                      <MorePhotos
                        remain={discover.data.unclassified_count - unclsList.length}
                        ids={discover.data.unclassified_ids}
                        title={`未分類（${discover.data.unclassified_count.toLocaleString()} 枚）`}
                      />
                    )}
                  </div>
                )
              })()}
            </article>
          )}
        </>
      )}
    </>
  )
}
