import { FolderSelect } from '../../components/FolderSelect'
import { lastSegment } from '../../utils/dayGroups'
import type { BulkMoveVM } from './useBulkMove'

/** どこから・どこへ を選ぶ欄 */
export function MoveTargets({ vm }: { vm: BulkMoveVM }) {
  const { destination, destinationName, destinationPath, mark, busy } = vm
  const isNew = destination?.kind === 'new'
  return (
    <article className="card bulk-targets">
      <div className="ctrl-field">
        <span className="ctrl-field-label">どこから</span>
        <FolderSelect
          label="どこから"
          groups={vm.sourceGroups}
          value={vm.source}
          text={vm.source && lastSegment(vm.source).replace(/^_(MY|AI)_/, '')}
          onChange={vm.setSource}
          placeholder="名前で探す"
          disabled={busy}
        />
      </div>
      <span className="bulk-targets-arrow" aria-hidden="true">
        →
      </span>
      <div className="ctrl-field">
        <span className="ctrl-field-label">どこへ</span>
        <FolderSelect
          label="どこへ"
          groups={vm.destinationGroups}
          value={destinationPath}
          text={isNew ? `${destinationName}（新しく作ります）` : destinationName}
          onChange={(path) => vm.setDestination({ kind: 'folder', path })}
          onCreate={(name) => vm.setDestination({ kind: 'new', name })}
          isTaken={vm.isTaken}
          placeholder="名前で探す・新しい名前を入れる（例: 仕事用）"
          disabled={busy}
        />
      </div>
      {isNew && (
        <div className="bulk-targets-note">
          <label className="ai-check-item">
            <input
              type="checkbox"
              checked={vm.excludeFromAi}
              disabled={busy}
              onChange={(e) => vm.setExcludeFromAi(e.target.checked)}
            />
            次のAI分類・日時まとめの対象から外す（フォルダ名の先頭に {mark} が付きます）
          </label>
          <span className="muted">作る場所: {vm.newFolderPath}</span>
        </div>
      )}
      {vm.destinationUnmarked && (
        <p className="muted bulk-targets-note">
          このフォルダには {mark} の印がありません。次のAI分類で、また動かされることがあります。
        </p>
      )}
    </article>
  )
}
