import { Spinner } from '../../components/Spinner'
import type { BulkMoveVM } from './useBulkMove'

/** 画面の下に貼り付く操作欄。何枚選んでいるかと、移す・戻す */
export function MoveBar({ vm }: { vm: BulkMoveVM }) {
  const { selectedCount, hiddenCount, listed, destination, destinationName, lastMove, busy } = vm
  const showLast = lastMove !== null && selectedCount === 0
  const allListed = listed.length > 0 && selectedCount - hiddenCount === listed.length
  return (
    <div className="bulk-bar" role="region" aria-label="選んだ写真を移す">
      <div className="bulk-bar-text" aria-live="polite">
        {showLast ? (
          <>
            <b>
              {lastMove.moved > 0
                ? `「${vm.lastMoveName}」へ ${lastMove.moved.toLocaleString()} 枚を移しました`
                : lastMove.already_in_place > 0
                  ? `もう「${vm.lastMoveName}」に入っていたので、動かした写真はありません`
                  : '動かした写真はありません'}
            </b>
            {lastMove.failed_ids.length > 0 && (
              <span className="muted">{lastMove.failed_ids.length.toLocaleString()} 枚は移せませんでした</span>
            )}
          </>
        ) : selectedCount > 0 ? (
          <>
            <b>
              {vm.selectedDayCount.toLocaleString()} 日・{selectedCount.toLocaleString()} 枚を選択中
            </b>
            {hiddenCount > 0 && (
              <span className="muted">うち {hiddenCount.toLocaleString()} 枚は、いまの一覧に出ていません</span>
            )}
          </>
        ) : (
          <span className="muted">移したい日にチェックを付けてください</span>
        )}
      </div>
      <div className="row">
        {showLast && lastMove.batch_id && (
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => vm.undo.mutate(lastMove.batch_id!)}
          >
            元に戻す
          </button>
        )}
        <button
          type="button"
          className="button ghost"
          disabled={busy || selectedCount === 0}
          onClick={vm.clearSelection}
        >
          選択をやめる
        </button>
        <button
          type="button"
          className="button secondary"
          disabled={busy || listed.length === 0 || allListed}
          title="いまの一覧にある日を、まだ出していない分も含めて全部選びます"
          onClick={() => vm.pickDays(vm.dayOrder)}
        >
          一覧の {listed.length.toLocaleString()} 枚を全部選ぶ
        </button>
        <button
          type="button"
          className="button bulk-bar-main"
          disabled={busy || selectedCount === 0 || !destination}
          onClick={() => destination && vm.move.mutate(destination)}
        >
          {vm.move.isPending && <Spinner size={14} inline />}
          {destination
            ? `「${destinationName}」へ ${selectedCount.toLocaleString()} 枚を移す`
            : '「どこへ」を選んでください'}
        </button>
      </div>
    </div>
  )
}
