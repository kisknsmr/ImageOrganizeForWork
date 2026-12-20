import { formatDateTime } from '../../utils/format'
import type { PeopleVM } from './usePeople'

export function ExportHistoryStep({ vm }: { vm: PeopleVM }) {
  const { undoMutation, openInExplorer, busy, peopleBatches } = vm
  return (
    <>
      {peopleBatches.length > 0 && (
        <article className="card">
          <h3>人物フォルダ出力の履歴（元に戻す）</h3>
          <div className="ai-history-list">
            {peopleBatches.map((b) => (
              <div key={b.batch_id} className="ai-history-row">
                <div>
                  <strong>{b.categories.join(' / ')}</strong>
                  <span className="muted" style={{ marginLeft: 10, fontSize: 12 }}>
                    {b.count.toLocaleString()} 件 · {formatDateTime(b.created_at)}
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
                          `この出力（${b.count.toLocaleString()} 件）を取り消しますか？（ハードリンク/コピーの場合は原本には一切触れず、作成したリンクだけ削除します）`,
                        )
                      ) {
                        undoMutation.mutate(b.batch_id)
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
