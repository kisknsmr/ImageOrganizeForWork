import { CardListBar } from '../../components/CardListBar'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import { toFlags, useRangeSelect } from '../../hooks/useRangeSelect'
import { useViewMode } from '../../hooks/useViewMode'
import { CategoryCard } from './CategoryCard'
import { UnclassifiedStep } from './UnclassifiedStep'
import type { AiOrganizeVM } from './useAiOrganize'

export function CategoryGridStep({ vm }: { vm: AiOrganizeVM }) {
  const {
    minScore,
    minCategoryCount,
    setAiIncluded,
    aiCaps,
    embeddedCount,
    totalFiles,
    isAiEmbedding,
    isPaused,
    discover,
    discovered,
    isAiIncluded,
  } = vm
  const view = useViewMode('ai-categories')
  const order = discovered.map((cat) => cat.id)
  const range = useRangeSelect(
    order,
    discovered.filter(isAiIncluded).map((cat) => cat.id),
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
      ) : isAiEmbedding && !isPaused && discovered.length === 0 ? (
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

          {isAiEmbedding && !isPaused && discovered.length > 0 && (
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

          {!discover.isPending && !discover.isError && discovered.length === 0 && (
            <div className="state-card">
              <p className="state-text">
                現在のしきい値（{minScore.toFixed(2)}）・最小枚数（{minCategoryCount} 枚）に該当するカテゴリーがありません。しきい値を少し下げるか最小枚数を減らしてみてください。
              </p>
            </div>
          )}

          {discovered.length > 0 && (
            <CardListBar view={view}>{discovered.length.toLocaleString()} 個のフォルダ候補</CardListBar>
          )}
          {discovered.length > 0 && (
            <div className={view.mode === 'grid' ? 'ai-category-grid' : 'card-rows'}>
              {discovered.map((cat) => (
                <CategoryCard
                  key={cat.id}
                  vm={vm}
                  cat={cat}
                  mode={view.mode}
                  onPick={(shift) => range.pick(cat.id, shift)}
                />
              ))}
            </div>
          )}

          <UnclassifiedStep vm={vm} />
        </>
      )}
    </>
  )
}
