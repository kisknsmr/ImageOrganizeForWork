import { useState } from 'react'
import type { AiMoveBatch } from '../types'
import { formatDateTime } from '../utils/format'

type RecentMovesProps = {
  batches: AiMoveBatch[]
  disabled?: boolean
  onUndo: (batchId: string) => void
  onOpen: (path: string) => void
  /** 元に戻す前の確認に足す説明 */
  note?: string
  /** はじめに出す回数。残りは押すと出る */
  initial?: number
}

/** フォルダ名が何百も並ばないように、はじめの 3 つだけ出す */
function namesOf(batch: AiMoveBatch): string {
  const rest = batch.categories.length - 3
  return batch.categories.slice(0, 3).join(' / ') + (rest > 0 ? ` ほか ${rest.toLocaleString()} 個` : '')
}

/** これまでの移動の一覧。1 回ぶんずつ、元の場所へ戻せる */
export function RecentMoves({ batches, disabled, onUndo, onOpen, note = '', initial = 3 }: RecentMovesProps) {
  const [all, setAll] = useState(false)
  if (batches.length === 0) return null
  return (
    <article className="card">
      <h3>これまでの移動（元に戻す）</h3>
      <div className="ai-history-list">
        {(all ? batches : batches.slice(0, initial)).map((b) => (
          <div key={b.batch_id} className="ai-history-row">
            <div>
              <strong>{namesOf(b)}</strong>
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
                  onClick={() => onOpen(b.destination_dir!)}
                >
                  フォルダを開く
                </button>
              )}
              <button
                type="button"
                className="button ghost"
                disabled={disabled}
                onClick={() => {
                  if (window.confirm(`移動した ${b.count.toLocaleString()} 枚を元の場所へ戻しますか？${note}`)) {
                    onUndo(b.batch_id)
                  }
                }}
              >
                元に戻す
              </button>
            </div>
          </div>
        ))}
      </div>
      {!all && batches.length > initial && (
        <button type="button" className="link-button recent-moves-more" onClick={() => setAll(true)}>
          その前の移動も見る（あと {batches.length - initial} 回）
        </button>
      )}
    </article>
  )
}
