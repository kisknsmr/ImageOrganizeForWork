import { formatDateTime } from '../../utils/format'
import type { AiOrganizeVM } from './useAiOrganize'

export function MoveHistoryStep({ vm }: { vm: AiOrganizeVM }) {
  const { undoBatch, openInExplorer, busy, recentBatches } = vm
  return (
    <>
      {recentBatches.length > 0 && (
        <article className="card">
          <h3>直前のカテゴリー移動履歴（元に戻す）</h3>
          <div className="ai-history-list">
            {recentBatches.map((b) => (
              <div key={b.batch_id} className="ai-history-row">
                <div>
                  <strong>{b.categories.join(' / ')}</strong>
                  <span className="muted" style={{ marginLeft: 10, fontSize: 12 }}>
                    {b.count.toLocaleString()} 枚 · {formatDateTime(b.created_at)}
                  </span>
                </div>
                <div className="row" style={{ gap: 6 }}>
                  {b.destination_dir && (
                    <button
                      type="button"
                      className="button ghost"
                      title={b.destination_dir}
                      onClick={() => openInExplorer(b.destination_dir!)}
                    >
                      フォルダを開く
                    </button>
                  )}
                  <button
                    type="button"
                    className="button ghost"
                    disabled={busy}
                    onClick={() => {
                      if (
                        window.confirm(
                          `移動した ${b.count.toLocaleString()} 枚を元のフォルダへ戻しますか？`,
                        )
                      ) {
                        undoBatch.mutate(b.batch_id)
                      }
                    }}
                  >
                    元に戻す
                  </button>
                </div>
              </div>
            ))}
          </div>
        </article>
      )}
    </>
  )
}
