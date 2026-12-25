import { useState } from 'react'
import { formatDateTime } from '../../utils/format'
import type { PeopleVM } from './usePeople'

const FIRST_ROWS = 1

/** これまでの統合。新しいものから順に、元に戻せる */
export function MergeHistoryStep({ vm }: { vm: PeopleVM }) {
  const { merges, undoMergeMutation, busy } = vm
  const [showAll, setShowAll] = useState(false)
  if (merges.length === 0) return null
  return (
    <article className="card">
      <h3>統合の履歴（元に戻す）</h3>
      <div className="ai-history-list">
        {(showAll ? merges : merges.slice(0, FIRST_ROWS)).map((m) => (
          <div key={m.id} className="ai-history-row">
            <div>
              <strong>
                {m.source_names.join('・')} → {m.target_name}
              </strong>
              <span className="muted merge-history-meta">
                {m.face_count.toLocaleString()} 顔
                {m.file_count > 0 && `・フォルダの中身 ${m.file_count.toLocaleString()} 件`} ·{' '}
                {formatDateTime(m.created_at)}
              </span>
            </div>
            <button
              type="button"
              className="button ghost"
              disabled={busy || !m.can_undo}
              title={
                m.can_undo
                  ? '別々の人に戻します。人物フォルダへ移した分も、元のフォルダへ返します'
                  : `「${m.target_name}」が、このあと別の人にまとめられています。先に、新しい統合を戻してください`
              }
              onClick={() => undoMergeMutation.mutate(m.id)}
            >
              元に戻す
            </button>
          </div>
        ))}
      </div>
      {merges.length > FIRST_ROWS && !showAll && (
        <button type="button" className="button ghost recent-moves-more" onClick={() => setShowAll(true)}>
          その前の統合も見る（あと {merges.length - FIRST_ROWS} 回）
        </button>
      )}
    </article>
  )
}
