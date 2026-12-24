import { useState, type ReactNode } from 'react'
import { LibraryTargetBar } from '../../components/LibraryTargetBar'
import { CardListBar } from '../../components/CardListBar'
import { MiniThumbs } from '../../components/MiniThumbs'
import { QueryState } from '../../components/QueryState'
import { SelectAllButton } from '../../components/SelectAllButton'
import { Spinner } from '../../components/Spinner'
import { toFlags, useRangeSelect, withShift } from '../../hooks/useRangeSelect'
import { useViewMode } from '../../hooks/useViewMode'
import type { OrganizeGroup, OrganizeUnit } from '../../types'
import type { AiOrganizeVM } from './useAiOrganize'

/** 一度に出すイベントの数。全部を一度に出すと、チェックを付けるたびに待たされる */
const EVENT_STEP = 60

function formatRange(group: OrganizeGroup): string {
  if (!group.start_time) return '日付不明'
  const start = group.start_time.slice(0, 10)
  const end = group.end_time?.slice(0, 10) ?? start
  return start === end ? start : `${start} 〜 ${end}`
}

export function TimeGroupsTab({ vm, history }: { vm: AiOrganizeVM; history: ReactNode }) {
  const {
    timeUnit,
    setTimeUnit,
    timeYear,
    setTimeYear,
    timeYears,
    gapHours,
    setGapHours,
    minGroupSize,
    setMinGroupSize,
    setTimeDestInput,
    timeNames,
    setTimeNames,
    setTimeIncluded,
    timePreview,
    timeGroups,
    isTimeIncluded,
    timeDestRoot,
    selectedTimeGroups,
    selectedTimeCount,
    timeApply,
  } = vm
  const [shownCount, setShownCount] = useState(EVENT_STEP)
  const view = useViewMode('time-groups')
  const order = timeGroups.map((group) => group.id)
  const range = useRangeSelect(
    order,
    timeGroups.filter(isTimeIncluded).map((group) => group.id),
    (ids) => setTimeIncluded((prev) => ({ ...prev, ...toFlags(order, ids) })),
  )
  return (
    <>
      <LibraryTargetBar label="まとめ対象フォルダ" disabled={vm.busy} />
      <div className="card ctrl-deck">
        <div className="ctrl-section">
          <div className="ctrl-section-head">
            <div className="ctrl-section-title-group">
              <span className="ctrl-step-badge">条件</span>
              <h3 className="ctrl-section-title">日時イベント検出フィルター</h3>
            </div>
            <span className="status-chip">
              <span className="status-dot" />
              {timeGroups.length} グループ検出
            </span>
          </div>

          <div className={`ctrl-grid ${timeUnit === 'gap' ? '' : 'cols-3'}`}>
            <label className="ctrl-field" title="撮影した日時で分けます">
              <span className="ctrl-field-label">まとめ方</span>
              <select
                className="input"
                value={timeUnit}
                onChange={(e) => setTimeUnit(e.target.value as OrganizeUnit)}
                disabled={timeApply.isPending}
              >
                <option value="day">1日ごと（標準）</option>
                <option value="gap">写真のない時間が続いたら分ける</option>
              </select>
            </label>
            {timeUnit === 'gap' && (
              <label className="ctrl-field">
                <span className="ctrl-field-label">別イベントにする間隔（時間）</span>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={168}
                  value={gapHours}
                  onChange={(e) => setGapHours(Math.min(168, Math.max(1, Number(e.target.value) || 1)))}
                  disabled={timeApply.isPending}
                />
              </label>
            )}
            <label className="ctrl-field">
              <span className="ctrl-field-label">まとめる最小枚数</span>
              <input
                className="input"
                type="number"
                min={1}
                max={1000}
                value={minGroupSize}
                onChange={(e) =>
                  setMinGroupSize(Math.min(1000, Math.max(1, Number(e.target.value) || 1)))
                }
                disabled={timeApply.isPending}
              />
            </label>
            <label className="ctrl-field" title="選んだ年のイベントだけを出します。整理されるのも、その年の分だけです">
              <span className="ctrl-field-label">表示する年</span>
              <select
                className="input"
                value={timeYear}
                onChange={(e) => {
                  setTimeYear(e.target.value)
                  setShownCount(EVENT_STEP)
                }}
                disabled={timeApply.isPending}
              >
                <option value="">すべての年</option>
                {timeYears.map((year) => (
                  <option key={year} value={year}>
                    {year}年
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        <div className="ctrl-action-bar">
          <div className="ctrl-section-head">
            <div className="ctrl-section-title-group">
              <span className="ctrl-step-badge action">実行</span>
              <h3 className="ctrl-section-title">整理先フォルダと一括移動</h3>
            </div>
            <SelectAllButton
              selected={selectedTimeGroups.length}
              onSelectAll={() => setTimeIncluded(toFlags(order, order))}
              onClear={() => setTimeIncluded({})}
              hint={`${timeYear ? `${timeYear}年` : 'すべての年'}のイベント ${timeGroups.length.toLocaleString()} 個を、まだ出していない分も含めて選びます。`}
              disabled={timeApply.isPending || timeGroups.length === 0}
            />
          </div>
          <div className="path-action-row">
            <input
              className="input"
              type="text"
              value={timeDestRoot}
              onChange={(e) => setTimeDestInput(e.target.value)}
              placeholder="整理先フォルダの絶対パス"
              disabled={timeApply.isPending}
              aria-label="日時イベントの整理先フォルダ"
            />
            <button
              className="button btn-fixed-primary"
              type="button"
              disabled={vm.busy || timeApply.isPending || !selectedTimeGroups.length || !timeDestRoot.trim()}
              onClick={() => {
                if (
                  window.confirm(
                    `${selectedTimeGroups.length} グループ（${selectedTimeCount} 件）を移動しますか？\n（あとから「元に戻す」で、元の場所へ戻せます）`,
                  )
                ) {
                  timeApply.mutate()
                }
              }}
            >
              {timeApply.isPending ? <Spinner size={14} inline /> : null}
              整理を実行 ({selectedTimeGroups.length} グループ / {selectedTimeCount} 件)
            </button>
          </div>
        </div>
      </div>

      {history}

      <QueryState
        isLoading={timePreview.isPending}
        isError={timePreview.isError}
        error={timePreview.error}
        isEmpty={!timePreview.isPending && !timePreview.isError && timeGroups.length === 0}
        loadingMessage="イベントグループを作成中..."
        emptyMessage="グループ化できるファイルがありません。"
      />

      {!timePreview.isPending && !timePreview.isError && (
        <>
          {timeGroups.length > 0 && (
            <CardListBar view={view}>{timeGroups.length.toLocaleString()} 個のイベント</CardListBar>
          )}
          <div className={view.mode === 'grid' ? 'list-grid' : 'card-rows'}>
          {timeGroups.slice(0, shownCount).map((group) => (
            <article key={group.id} className={`card time-card ${isTimeIncluded(group) ? 'selected' : ''}`}>
              <div className="ai-cat-head">
                <label className="muted ai-cat-check">
                  <input
                    type="checkbox"
                    checked={isTimeIncluded(group)}
                    onChange={(e) => range.pick(group.id, withShift(e))}
                  />
                  {formatRange(group)}
                </label>
                <span className="status-chip">{group.count} 件</span>
              </div>
              <input
                className="input"
                type="text"
                value={timeNames[group.id] ?? group.suggested_name}
                onChange={(e) => setTimeNames((prev) => ({ ...prev, [group.id]: e.target.value }))}
              />
              <MiniThumbs
                targets={group.items.map((it) => ({
                  id: it.id,
                  filename: it.filename,
                  path: it.path,
                  contextLabel: timeNames[group.id] ?? group.suggested_name,
                }))}
                total={group.count}
                allIds={group.file_ids}
                slots={view.mode === 'grid' ? 8 : 5}
                groupTitle={`${timeNames[group.id] ?? group.suggested_name}（${group.count.toLocaleString()} 枚）`}
              />
            </article>
          ))}
          </div>
          {timeGroups.length > shownCount && (
            <button
              type="button"
              className="button secondary show-more"
              onClick={() => setShownCount((n) => n + EVENT_STEP)}
            >
              もっと見る（あと {(timeGroups.length - shownCount).toLocaleString()} 個）
            </button>
          )}
        </>
      )}
    </>
  )
}
