import { api } from '../../api/client'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import type { OrganizeGroup } from '../../types'
import type { AiOrganizeVM } from './useAiOrganize'

function formatRange(group: OrganizeGroup): string {
  if (!group.start_time) return '日付不明'
  const start = group.start_time.slice(0, 10)
  const end = group.end_time?.slice(0, 10) ?? start
  return start === end ? start : `${start} 〜 ${end}`
}


export function TimeGroupsTab({ vm }: { vm: AiOrganizeVM }) {
  const {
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
  return (
    <>
      <div className="toolbar">
        <div className="toolbar-group">
          <span className="status-chip">
            <span className="status-dot" />
            {timeGroups.length} groups
          </span>
          <label className="muted">
            イベント間隔(時間):
            <input
              className="input"
              type="number"
              min={1}
              max={168}
              value={gapHours}
              onChange={(e) => setGapHours(Math.min(168, Math.max(1, Number(e.target.value) || 1)))}
              disabled={timeApply.isPending}
              style={{ width: 72, marginLeft: 8 }}
            />
          </label>
          <label className="muted">
            最小枚数:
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
              style={{ width: 64, marginLeft: 8 }}
            />
          </label>
        </div>
        <div className="toolbar-group">
          <input
            className="input"
            type="text"
            value={timeDestRoot}
            onChange={(e) => setTimeDestInput(e.target.value)}
            placeholder="整理先フォルダの絶対パス"
            disabled={timeApply.isPending}
          />
          <button
            className="button"
            type="button"
            disabled={timeApply.isPending || !selectedTimeGroups.length || !timeDestRoot.trim()}
            onClick={() => {
              if (
                window.confirm(
                  `${selectedTimeGroups.length} グループ（${selectedTimeCount} 件）を移動しますか？`,
                )
              ) {
                timeApply.mutate()
              }
            }}
          >
            {timeApply.isPending ? <Spinner size={14} inline /> : null}
            整理を実行 ({selectedTimeGroups.length} / {selectedTimeCount} 件)
          </button>
        </div>
      </div>

      <QueryState
        isLoading={timePreview.isPending}
        isError={timePreview.isError}
        error={timePreview.error}
        isEmpty={!timePreview.isPending && !timePreview.isError && timeGroups.length === 0}
        loadingMessage="イベントグループを作成中..."
        emptyMessage="グループ化できるファイルがありません。"
      />

      {!timePreview.isPending && !timePreview.isError && (
        <div className="list-grid">
          {timeGroups.map((group) => (
            <article key={group.id} className={`card ${isTimeIncluded(group) ? 'selected' : ''}`}>
              <div className="toolbar-group" style={{ justifyContent: 'space-between', width: '100%' }}>
                <label className="muted" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={isTimeIncluded(group)}
                    onChange={(e) =>
                      setTimeIncluded((prev) => ({ ...prev, [group.id]: e.target.checked }))
                    }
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
              <div className="ai-cat-thumbs">
                {group.items.map((item) => (
                  <div key={item.id} className="ai-mini-thumb" title={item.filename}>
                    <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                  </div>
                ))}
              </div>
            </article>
          ))}
        </div>
      )}
    </>
  )
}
