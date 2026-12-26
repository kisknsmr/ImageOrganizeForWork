import { useState } from 'react'
import { CardListBar } from '../../components/CardListBar'
import { QueryState } from '../../components/QueryState'
import { SelectAllButton } from '../../components/SelectAllButton'
import { Spinner } from '../../components/Spinner'
import { toFlags, useRangeSelect } from '../../hooks/useRangeSelect'
import { useViewMode } from '../../hooks/useViewMode'
import type { AiDiscoveredCategory } from '../../types'
import { CategoryCard } from './CategoryCard'
import { UnclassifiedStep } from './UnclassifiedStep'
import type { AiOrganizeVM } from './useAiOrganize'

/** 一度に出す候補の数。全部を一度に出すと、チェックを付けるたびに待たされる */
const STEP = 24

/** 候補の種類ごとの見出し。確かな手がかりのものから並べる */
const SECTIONS: { key: string; title: string; hint: string; sources: AiDiscoveredCategory['source'][] }[] = [
  {
    key: 'place',
    title: '名前を付けた場所の写真',
    hint: '「よく行く場所」で付けた名前のフォルダへ移します',
    sources: ['place'],
  },
  {
    key: 'folder',
    title: 'もう分けたフォルダに入れる写真',
    hint: 'フォルダの中の写真に似ていて、撮った日や場所も近い写真です',
    sources: ['folder'],
  },
  {
    key: 'theme',
    title: 'テーマに合う写真',
    hint: '食事・旅行などの言葉に近い写真です',
    sources: ['custom', 'builtin'],
  },
  {
    key: 'cluster',
    title: '新しいまとまり',
    hint: '見た目・撮った日・場所の近い写真です。名前は直せます',
    sources: ['cluster'],
  },
]

export function CategoryGridStep({ vm }: { vm: AiOrganizeVM }) {
  const {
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
    busy,
  } = vm
  const view = useViewMode('ai-categories')
  const [shown, setShown] = useState<Record<string, number>>({})
  const sections = SECTIONS.map((section) => {
    const cats = discovered.filter((cat) => section.sources.includes(cat.source))
    return { ...section, cats, shown: cats.slice(0, shown[section.key] ?? STEP) }
  }).filter((section) => section.cats.length > 0)
  const order = sections.flatMap((section) => section.cats.map((cat) => cat.id))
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
                この条件に合う候補はありません。「分類の厳しさ」を「広めに拾う」にするか、最小枚数（いま {minCategoryCount} 枚）を減らしてみてください。
              </p>
            </div>
          )}

          {discovered.length > 0 && (
            <CardListBar view={view}>{discovered.length.toLocaleString()} 個のフォルダ候補</CardListBar>
          )}
          {sections.map((section) => {
            const ids = section.cats.map((cat) => cat.id)
            const photos = section.cats.reduce((sum, cat) => sum + cat.count, 0)
            const rest = section.cats.length - section.shown.length
            return (
              <section key={section.key} className="ai-cat-section" aria-label={section.title}>
                <header className="ai-cat-section-head">
                  <h3>{section.title}</h3>
                  <span className="muted ai-cat-section-count">
                    {section.cats.length.toLocaleString()} 個 · {photos.toLocaleString()} 枚
                  </span>
                  <span className="muted ai-cat-section-hint">{section.hint}</span>
                  <SelectAllButton
                    selected={section.cats.filter(isAiIncluded).length}
                    onSelectAll={() => setAiIncluded((prev) => ({ ...prev, ...toFlags(ids, ids) }))}
                    onClear={() => setAiIncluded((prev) => ({ ...prev, ...toFlags(ids, []) }))}
                    hint={`「${section.title}」の ${ids.length.toLocaleString()} 個を、まだ出していない分も含めて選びます。`}
                    disabled={busy}
                  />
                </header>
                <div className={view.mode === 'grid' ? 'ai-category-grid' : 'card-rows'}>
                  {section.shown.map((cat) => (
                    <CategoryCard
                      key={cat.id}
                      vm={vm}
                      cat={cat}
                      mode={view.mode}
                      onPick={(shift) => range.pick(cat.id, shift)}
                    />
                  ))}
                </div>
                {rest > 0 && (
                  <button
                    type="button"
                    className="button secondary show-more"
                    onClick={() => setShown((prev) => ({ ...prev, [section.key]: section.shown.length + STEP }))}
                  >
                    もっと見る（あと {rest.toLocaleString()} 個）
                  </button>
                )}
              </section>
            )
          })}

          <UnclassifiedStep vm={vm} />
        </>
      )}
    </>
  )
}
