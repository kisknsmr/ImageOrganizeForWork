import { CardListBar } from '../../components/CardListBar'
import { MiniThumbs } from '../../components/MiniThumbs'
import { Spinner } from '../../components/Spinner'
import { toFlags, useRangeSelect } from '../../hooks/useRangeSelect'
import { useViewMode } from '../../hooks/useViewMode'
import { CategoryCard } from './CategoryCard'
import type { AiOrganizeVM } from './useAiOrganize'

/** 1 組に入る枚数のめやす。小さいほど細かく分かれる */
const DETAIL_CHOICES = [
  { value: 60, label: 'ざっくり（大きなまとまり）' },
  { value: 30, label: 'ふつう' },
  { value: 12, label: '細かく（小さなまとまり）' },
]

/** どこにも入らなかった写真。この写真だけを、条件を変えて何度でもまとめ直せる */
export function UnclassifiedStep({ vm }: { vm: AiOrganizeVM }) {
  const {
    discover,
    unclassified,
    regrouped,
    leftoverIds,
    leftoverItems,
    regroup,
    regroupDone,
    regroupOptions,
    setRegroupOptions,
    isAiIncluded,
    setAiIncluded,
    busy,
  } = vm
  const view = useViewMode('ai-regroup')
  const order = regrouped.map((cat) => cat.id)
  const range = useRangeSelect(
    order,
    regrouped.filter(isAiIncluded).map((cat) => cat.id),
    (ids) => setAiIncluded((prev) => ({ ...prev, ...toFlags(order, ids) })),
  )
  if (!discover.data || unclassified.length === 0) return null

  const grouped = unclassified.length - leftoverIds.length
  return (
    <>
      <article className="card ai-unclassified-card">
        <div className="card-header">
          <h3>
            未分類: {leftoverIds.length.toLocaleString()} 枚
            {grouped > 0 && <span className="muted">（ほか {grouped.toLocaleString()} 枚は下の候補に入りました）</span>}
          </h3>
        </div>

        <div className="regroup-line">
          <label className="field-inline" title="1 つのフォルダ候補に、どれくらいの枚数を入れるかのめやすです">
            分け方
            <select
              className="input"
              value={regroupOptions.photosPerGroup}
              onChange={(e) => setRegroupOptions((prev) => ({ ...prev, photosPerGroup: Number(e.target.value) }))}
            >
              {DETAIL_CHOICES.map((choice) => (
                <option key={choice.value} value={choice.value}>
                  {choice.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field-inline" title="高いほど、よく似た写真だけを集めます。低いほど、多くの写真を拾います">
            似ている度合い
            <input
              type="range"
              min={0.7}
              max={0.92}
              step={0.02}
              value={regroupOptions.minSimilarity}
              onChange={(e) => setRegroupOptions((prev) => ({ ...prev, minSimilarity: Number(e.target.value) }))}
            />
            <span className="ctrl-range-val">{regroupOptions.minSimilarity.toFixed(2)}</span>
          </label>
          <label className="field-inline" title="この枚数より少ないまとまりは、候補に出しません">
            最小枚数
            <select
              className="input"
              value={regroupOptions.minCount}
              onChange={(e) => setRegroupOptions((prev) => ({ ...prev, minCount: Number(e.target.value) }))}
            >
              {[2, 3, 5, 10, 20].map((n) => (
                <option key={n} value={n}>
                  {n} 枚〜
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="button"
            disabled={busy || regroup.isPending}
            title="上の候補は変えずに、未分類の写真だけをまとめ直します。写真は動きません"
            onClick={() => regroup.mutate()}
          >
            {regroup.isPending ? <Spinner size={14} inline /> : null}
            {regroupDone ? 'この条件でもう一度まとめ直す' : 'この写真だけまとめ直す'}
          </button>
        </div>

        {regroupDone && regrouped.length === 0 && (
          <p className="muted">
            この条件では、まとまりが見つかりませんでした。「似ている度合い」か「最小枚数」を下げてみてください。
          </p>
        )}

        {leftoverIds.length > 0 && (
          <MiniThumbs
            targets={leftoverItems.map((it) => ({
              id: it.id,
              filename: it.filename,
              path: it.path,
              contextLabel: '未分類',
            }))}
            total={leftoverIds.length}
            allIds={leftoverIds}
            slots={8}
            groupTitle={`未分類（${leftoverIds.length.toLocaleString()} 枚）`}
          />
        )}
      </article>

      {regrouped.length > 0 && (
        <>
          <CardListBar view={view}>まとめ直した候補 {regrouped.length.toLocaleString()} 個</CardListBar>
          <div className={view.mode === 'grid' ? 'ai-category-grid' : 'card-rows'}>
            {regrouped.map((cat) => (
              <CategoryCard
                key={cat.id}
                vm={vm}
                cat={cat}
                mode={view.mode}
                onPick={(shift) => range.pick(cat.id, shift)}
              />
            ))}
          </div>
        </>
      )}
    </>
  )
}
