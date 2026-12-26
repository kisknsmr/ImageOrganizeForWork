import { usePeople } from './people/usePeople'
import { FaceScanStep } from './people/FaceScanStep'
import { ClusterStep } from './people/ClusterStep'
import { PeopleGridStep } from './people/PeopleGridStep'
import { ExportHistoryStep } from './people/ExportHistoryStep'
import { MergeHistoryStep } from './people/MergeHistoryStep'

export function PeoplePage() {
  const vm = usePeople()
  const { prefix } = vm

  return (
    <section className="page wide ai-page">
      <header className="page-header ai-header-row">
        <div>
          <h2>AI 人物振り分け</h2>
          <p className="page-subtitle">
            写真の顔を AI が人物ごとにまとめます。チェックした人だけ「{prefix}名前」フォルダを作ります（ドライブの形式によっては写真のコピーになり、その分の容量を使います）。
          </p>
        </div>
      </header>

      {/* Step 1: 顔スキャン状況 */}
      <FaceScanStep vm={vm} />

      {/* Step 2: クラスタリング調整 & 出力コントロール */}
      <ClusterStep vm={vm} />

      {/* 統合の履歴（Undo）。すぐ戻せるように、一覧の上に出す */}
      <MergeHistoryStep vm={vm} />

      {/* Step 3: 人物カード一覧 */}
      <PeopleGridStep vm={vm} />

      {/* Step 4: 人物フォルダ出力の履歴（Undo） */}
      <ExportHistoryStep vm={vm} />
    </section>
  )
}
