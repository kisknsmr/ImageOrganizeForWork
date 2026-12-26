import { FolderSelect } from '../../components/FolderSelect'
import type { OrganizeVM } from './useOrganize'

/** 「フォルダへ移す」。選ぶとすぐ移す（あとから元に戻せる） */
export function MoveSelect({ vm, ids }: { vm: OrganizeVM; ids: number[] }) {
  return (
    <div className="move-select">
      <FolderSelect
        label="移す先のフォルダ"
        groups={vm.targetGroups}
        value=""
        text="フォルダへ移す"
        onChange={(path) => vm.moveTo(ids, path)}
        onCreate={(name) => vm.moveToNew(ids, name)}
        isTaken={vm.isTaken}
        placeholder="名前で探す・新しい名前を入れる"
        disabled={vm.busy || ids.length === 0}
      />
    </div>
  )
}
