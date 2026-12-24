import { type CrossEventPanelProps, useCrossEvent } from './cross-event/useCrossEvent'
import { FolderStep } from './cross-event/FolderStep'
import { ParamsStep } from './cross-event/ParamsStep'
import { EventCardsStep } from './cross-event/EventCardsStep'
import { RecentMoves } from './RecentMoves'

export function CrossEventPanel(props: CrossEventPanelProps) {
  const vm = useCrossEvent(props)

  return (
    <>
      {/* Step 1: 深掘り対象フォルダ選択 ＋ EXIF 撮影日時・GPS キャッシュ状況 */}
      <FolderStep vm={vm} />

      {/* Step 2: クロス分類パラメーター & 場所名取得 & 一括実行バー */}
      <ParamsStep vm={vm} />

      {/* Step 3: イベントまとめ候補カード一覧 */}
      <EventCardsStep vm={vm} />

      {/* Step 4: 移動履歴（フォルダを開く / Undo） */}
      <RecentMoves
        batches={vm.recentBatches}
        disabled={vm.busy}
        onUndo={(batchId) => vm.undoMutation.mutate(batchId)}
        onOpen={vm.openInExplorer}
        note="（リンクで入れた写真は、リンクだけを消します）"
      />
    </>
  )
}
