import { usePeople } from './people/usePeople'
import { FaceScanStep } from './people/FaceScanStep'
import { ClusterStep } from './people/ClusterStep'
import { PeopleGridStep } from './people/PeopleGridStep'
import { ExportHistoryStep } from './people/ExportHistoryStep'

export function PeoplePage() {
  const vm = usePeople()
  const { prefix } = vm

  return (
    <section className="page wide ai-page">
      <header className="page-header ai-header-row">
        <div>
          <h2>人物判定（顔認識・人別フォルダ）</h2>
          <p className="page-subtitle">
            写真内の顔をローカル AI（YuNet + SFace）で自動グループ化し、チェックした人物だけを NTFS ハードリンク（追加容量 0 バイト）で「{prefix}名前」フォルダへまとめます。
          </p>
        </div>
      </header>

      {/* Step 1: 顔スキャン状況 */}
      <FaceScanStep vm={vm} />

      {/* Step 2: クラスタリング調整 & 出力コントロール */}
      <ClusterStep vm={vm} />

      {/* Step 3: 人物カード一覧 */}
      <PeopleGridStep vm={vm} />

      {/* Step 4: 人物フォルダ出力履歴（Undo） */}
      <ExportHistoryStep vm={vm} />
    </section>
  )
}
