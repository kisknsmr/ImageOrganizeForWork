import { useState } from 'react'
import { GroupViewer } from '../../components/GroupViewer'
import { MiniThumbs } from '../../components/MiniThumbs'
import { Spinner } from '../../components/Spinner'
import { withShift } from '../../hooks/useRangeSelect'
import type { ViewMode } from '../../hooks/useViewMode'
import type { AiDiscoveredCategory } from '../../types'
import { lastSegment } from '../../utils/dayGroups'
import type { AiOrganizeVM } from './useAiOrganize'

type SourceLook = {
  label: string
  cls: string
  /** 数字の見せ方。種類によって意味が違うので、言葉もそろえない */
  score?: (score: number) => string
  hint?: string
}

/** 見込みは試した結果から出すので、「必ず正しい」とは言わない */
const percent = (score: number) => `${Math.min(99, Math.round(score * 100))}%`
const plain = (score: number) => score.toFixed(2)

const SOURCES: Record<AiDiscoveredCategory['source'], SourceLook> = {
  place: { label: '名前を付けた場所', cls: 'ai-badge-custom' },
  folder: {
    label: 'もうあるフォルダへ',
    cls: 'ai-badge-custom',
    score: (score) => `正しい見込み ${percent(score)}`,
    hint: '分けた写真で試したときの正しさから出した数字です。90% なら、10 枚に 1 枚ほどまちがいがあります',
  },
  builtin: {
    label: 'テーマ',
    cls: 'ai-badge-builtin',
    score: (score) => `近さ ${plain(score)}`,
    hint: 'テーマの言葉と写真の近さです。0.3 あれば、かなり近い写真です',
  },
  custom: {
    label: '足したテーマ',
    cls: 'ai-badge-custom',
    score: (score) => `近さ ${plain(score)}`,
    hint: 'テーマの言葉と写真の近さです。0.3 あれば、かなり近い写真です',
  },
  cluster: {
    label: '新しいまとまり',
    cls: 'ai-badge-cluster',
    score: (score) => `そろい具合 ${plain(score)}`,
    hint: 'まとまりの中の写真どうしが、どれくらい似ているかです。1 に近いほどそろっています',
  },
  regroup: {
    label: 'まとめ直し',
    cls: 'ai-badge-cluster',
    score: (score) => `そろい具合 ${plain(score)}`,
    hint: 'まとまりの中の写真どうしが、どれくらい似ているかです。1 に近いほどそろっています',
  },
}

type CategoryCardProps = {
  vm: AiOrganizeVM
  cat: AiDiscoveredCategory
  mode: ViewMode
  onPick: (shift: boolean) => void
}

/** フォルダ候補 1 つぶんのカード。写真を選び直したり、このフォルダだけ移したりできる */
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
    keptIds,
    setKeptIds,
    aiDestRoot,
    runAiApply,
    busy,
  } = vm
  const [open, setOpen] = useState(false)
  const checked = isAiIncluded(cat)
  const isMovingThis = (isAiMoving || aiApply.isPending) && movingCatIds.includes(cat.id)
  const look = SOURCES[cat.source]
  const editedName = aiNames[cat.id] ?? cat.name
  const folderName = cat.folder ? lastSegment(cat.folder) : withAiPrefix(editedName)
  const kept = keptIds(cat)
  const selection = { selected: new Set(kept), onChange: (ids: number[]) => setKeptIds(cat, ids) }
  const title = `${folderName}（${cat.count.toLocaleString()} 枚）`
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
          <span className={`ai-badge ${look.cls}`}>{look.label}</span>
        </label>
        <span className="ai-cat-meta" title={look.hint}>
          <b>{kept.length.toLocaleString()}</b>
          {kept.length < cat.count && ` / ${cat.count.toLocaleString()}`} 枚
          {look.score && ` · ${look.score(cat.avg_score)}`}
        </span>
      </div>

      <div className="ai-cat-naming">
        <div className={`ai-cat-name-row ${cat.folder ? 'no-prefix' : ''}`}>
          {cat.folder ? (
            <span className="ai-cat-folder" title={cat.folder}>
              {folderName}
            </span>
          ) : (
            <>
              <span className="ai-prefix-pill" title="AI が分類したフォルダの印（次の自動分類では動かしません）">
                {aiPrefix}
              </span>
              <input
                type="text"
                className="input ai-cat-name-input"
                value={editedName}
                disabled={busy}
                aria-label="作成するフォルダ名"
                onChange={(e) => setAiNames((prev) => ({ ...prev, [cat.id]: e.target.value }))}
              />
            </>
          )}
          <button
            type="button"
            className="button secondary ai-cat-move-btn"
            disabled={busy || !aiDestRoot.trim() || kept.length === 0}
            title={`この ${kept.length.toLocaleString()} 枚だけを「${folderName}」フォルダへ移動`}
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
        <div className="ai-cat-clues">
          <span className="muted" title={cat.clues}>
            {cat.clues}
          </span>
          <button
            type="button"
            className="link-button"
            disabled={busy}
            title="写真を全部並べます。まちがっている写真は、四角のチェックを外すと移しません"
            onClick={() => setOpen(true)}
          >
            中を見て選ぶ
          </button>
        </div>
      </div>

      <MiniThumbs
        targets={cat.items.map((it) => ({
          id: it.id,
          filename: it.filename,
          path: it.path,
          contextLabel: folderName,
          contextBadge: look.score?.(it.score),
        }))}
        total={cat.count}
        allIds={cat.file_ids}
        slots={mode === 'grid' ? 8 : 5}
        groupTitle={title}
        corner={(idx) => {
          if (!look.score) return ''
          return cat.source === 'folder' ? percent(cat.items[idx].score) : plain(cat.items[idx].score)
        }}
        selection={selection}
      />
      {open && (
        <GroupViewer ids={cat.file_ids} title={title} selection={selection} onClose={() => setOpen(false)} />
      )}
    </article>
  )
}
