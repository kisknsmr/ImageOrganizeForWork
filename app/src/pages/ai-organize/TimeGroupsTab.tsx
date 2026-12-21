import { api } from '../../api/client'
import { LibraryTargetBar } from '../../components/LibraryTargetBar'
import { usePhotoPreview } from '../../components/photoPreviewStore'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import type { OrganizeGroup, PreviewTarget } from '../../types'
import type { AiOrganizeVM } from './useAiOrganize'

function formatRange(group: OrganizeGroup): string {
  if (!group.start_time) return '日付不明'
  const start = group.start_time.slice(0, 10)
  const end = group.end_time?.slice(0, 10) ?? start
  return start === end ? start : `${start} 〜 ${end}`
}


export function TimeGroupsTab({ vm }: { vm: AiOrganizeVM }) {
  const { activeItem, openPreview } = usePhotoPreview()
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

          <div className="ctrl-grid cols-2">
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
            <label className="ctrl-field">
              <span className="ctrl-field-label">グループ化する最小枚数</span>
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
          </div>
        </div>

        <div className="ctrl-action-bar">
          <div className="ctrl-section-head">
            <div className="ctrl-section-title-group">
              <span className="ctrl-step-badge action">実行</span>
              <h3 className="ctrl-section-title">整理先フォルダと一括移動</h3>
            </div>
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
              整理を実行 ({selectedTimeGroups.length} グループ / {selectedTimeCount} 件)
            </button>
          </div>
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
              {(() => {
                const hasMore = group.count > 8
                const shown = group.items.slice(0, hasMore ? 7 : 8)
                const remain = group.count - shown.length
                const emptyCount = Math.max(0, 8 - shown.length - (remain > 0 ? 1 : 0))
                const groupName = timeNames[group.id] ?? group.suggested_name
                const previewList: PreviewTarget[] = group.items.map((it) => ({
                  id: it.id,
                  filename: it.filename,
                  path: it.path,
                  contextLabel: groupName,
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
                            groupTitle: `${groupName}（${group.count.toLocaleString()} 枚）`,
                          })
                        }
                      >
                        <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                      </button>
                    ))}
                    {remain > 0 && (
                      <div className="ai-mini-more">+{remain.toLocaleString()}</div>
                    )}
                    {Array.from({ length: emptyCount }).map((_, idx) => (
                      <div key={`tg-empty-${idx}`} className="ai-mini-empty" aria-hidden="true" />
                    ))}
                  </div>
                )
              })()}
            </article>
          ))}
        </div>
      )}
    </>
  )
}
