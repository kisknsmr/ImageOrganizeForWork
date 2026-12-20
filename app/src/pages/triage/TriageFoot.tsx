import { Spinner } from '../../components/Spinner'
import type { TriageVM } from './useTriage'

export function TriageFoot({ vm }: { vm: TriageVM }) {
  const {
    history,
    showFolderPanel,
    setShowFolderPanel,
    discardedTotal,
    trashDiscardedMutation,
    trashDiscarded,
    undo,
    busy,
  } = vm
  return (
    <>
      <div className="triage-foot">
        <button
          className="button secondary"
          type="button"
          onClick={() => void undo()}
          disabled={busy || !history.length}
        >
          {busy ? <Spinner size={14} inline /> : null}
          戻す（Ctrl+Z）
        </button>
        <button
          className="button danger"
          type="button"
          onClick={trashDiscarded}
          disabled={busy || trashDiscardedMutation.isPending || !discardedTotal}
          title="Discard 判定したファイルをまとめてゴミ箱へ移動します"
        >
          {trashDiscardedMutation.isPending ? <Spinner size={14} inline /> : null}
          Discard {discardedTotal.toLocaleString()}枚をゴミ箱へ移動
        </button>
        <button
          className={`button ghost ${showFolderPanel ? 'active' : ''}`}
          type="button"
          onClick={() => setShowFolderPanel((v) => !v)}
          title="右側にフォルダツリーを表示し、ドラッグ移動できるようにします"
        >
          {showFolderPanel ? 'フォルダ移動パネルを閉じる' : 'フォルダへ移動...'}
        </button>
        <span className="triage-hint">
          <kbd>A</kbd> Discard / <kbd>S</kbd> Skip / <kbd>D</kbd> Keep — 押した瞬間に次へ進みます。間違えたら{' '}
          <kbd>Ctrl+Z</kbd>。
        </span>
      </div>
    </>
  )
}
