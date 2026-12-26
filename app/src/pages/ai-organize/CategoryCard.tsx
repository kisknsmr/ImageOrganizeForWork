import { MiniThumbs } from '../../components/MiniThumbs'
import { Spinner } from '../../components/Spinner'
import { withShift } from '../../hooks/useRangeSelect'
import type { ViewMode } from '../../hooks/useViewMode'
import type { AiDiscoveredCategory } from '../../types'
import type { AiOrganizeVM } from './useAiOrganize'

const SOURCE_BADGE: Record<AiDiscoveredCategory['source'], { label: string; cls: string }> = {
  builtin: { label: '自動発見', cls: 'ai-badge-builtin' },
  custom: { label: 'カスタム', cls: 'ai-badge-custom' },
  cluster: { label: '未知グループ（命名可）', cls: 'ai-badge-cluster' },
  regroup: { label: 'まとめ直し（命名可）', cls: 'ai-badge-cluster' },
}

type CategoryCardProps = {
  vm: AiOrganizeVM
  cat: AiDiscoveredCategory
  mode: ViewMode
  onPick: (shift: boolean) => void
}

/** フォルダ候補 1 つぶんのカード。名前を直して、このフォルダだけ移すこともできる */
export function CategoryCard({ vm, cat, mode, onPick }: CategoryCardProps) {
  const {
    aiNames,
    setAiNames,
    movingCatIds,
    isAiMoving,
    aiApply,
    aiPrefix,
    withAiPrefix,
    isAiIncluded,
    aiDestRoot,
    runAiApply,
    busy,
  } = vm
  const checked = isAiIncluded(cat)
  const isMovingThis = (isAiMoving || aiApply.isPending) && movingCatIds.includes(cat.id)
  const badge = SOURCE_BADGE[cat.source]
  const displayName = aiNames[cat.id] ?? cat.name
  return (
    <article className={`card ai-cat-card ${checked ? 'selected' : ''} ${isMovingThis ? 'moving' : ''}`}>
      <div className="ai-cat-head">
        <label className="ai-cat-check">
          <input
            type="checkbox"
            checked={checked}
            disabled={busy}
            onChange={(e) => onPick(withShift(e))}
          />
          <span className={`ai-badge ${badge.cls}`}>{badge.label}</span>
        </label>
        <span className="ai-cat-meta">
          <b>{cat.count.toLocaleString()}</b> 枚 · 信頼度 {cat.avg_score.toFixed(2)}
        </span>
      </div>

      <div className="ai-cat-name-row">
        <span className="ai-prefix-pill" title="AI が分類したフォルダの印（次の自動分類では動かしません）">
          {aiPrefix}
        </span>
        <input
          type="text"
          className="input ai-cat-name-input"
          value={displayName}
          disabled={busy}
          aria-label="作成するフォルダ名"
          onChange={(e) => setAiNames((prev) => ({ ...prev, [cat.id]: e.target.value }))}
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
        slots={mode === 'grid' ? 8 : 5}
        groupTitle={`${aiPrefix}${displayName}（${cat.count.toLocaleString()} 枚）`}
        corner={(idx) => cat.items[idx].score.toFixed(2)}
      />
    </article>
  )
}
