import { useState, type DragEvent } from 'react'
import { ChevronIcon, FolderIcon } from '../../components/icons'
import { hasFileDrag, readFileDragPayload } from '../../hooks/useDraggableFiles'
import { filterFolderTree, folderRows, samePath } from '../../utils/folderTree'
import type { OrganizeVM } from './useOrganize'

/** 左のフォルダ一覧。押すとそのフォルダの写真だけを出す。写真を引っぱってくると、そこへ移す */
export function FolderNav({ vm }: { vm: OrganizeVM }) {
  const [word, setWord] = useState('')
  const [over, setOver] = useState<string | null>(null)
  const searching = word.trim() !== ''
  const isOpen = (path: string) =>
    searching || path === vm.root?.path || vm.opened.some((p) => samePath(p, path))
  const rows = folderRows(filterFolderTree(vm.tree, word), (node) => isOpen(node.path))

  const onDragOver = (path: string) => (e: DragEvent<HTMLElement>) => {
    if (vm.busy || !hasFileDrag(e)) return
    e.preventDefault()
    e.dataTransfer.dropEffect = 'move'
    setOver(path)
  }
  const onDrop = (path: string) => (e: DragEvent<HTMLElement>) => {
    setOver(null)
    const ids = readFileDragPayload(e)?.ids ?? []
    if (vm.busy || ids.length === 0) return
    e.preventDefault()
    vm.moveTo(ids, path)
  }

  return (
    <aside className="folder-nav" aria-label="フォルダを選ぶ">
      <input
        type="search"
        className="input"
        placeholder="フォルダを探す"
        aria-label="フォルダを探す"
        value={word}
        onChange={(e) => setWord(e.target.value)}
      />
      <div className="folder-drop-list" role="tree" aria-label="フォルダ">
        {rows.length === 0 && <p className="muted folder-nav-empty">合うフォルダはありません。</p>}
        {rows.map(({ node, depth }) => {
          const hasChildren = node.children.length > 0
          const open = hasChildren && isOpen(node.path)
          const active = samePath(node.path, vm.folder)
          return (
            <div
              key={node.path}
              role="treeitem"
              tabIndex={0}
              aria-level={depth + 1}
              aria-selected={active}
              aria-expanded={hasChildren ? open : undefined}
              className={`folder-tree-row ${active ? 'active' : ''} ${over === node.path ? 'over' : ''}`}
              style={{ paddingLeft: 4 + depth * 12 }}
              title={`${node.path}\n全部で ${node.total.toLocaleString()} 枚・まだ判定していない ${node.remaining.toLocaleString()} 枚`}
              onClick={() => vm.setFolder(node.path)}
              onKeyDown={(e) => {
                if (e.target !== e.currentTarget || (e.key !== 'Enter' && e.key !== ' ')) return
                e.preventDefault()
                vm.setFolder(node.path)
              }}
              onDragOver={onDragOver(node.path)}
              onDragLeave={() => setOver(null)}
              onDrop={onDrop(node.path)}
            >
              {hasChildren && depth > 0 ? (
                <button
                  type="button"
                  className="folder-tree-toggle"
                  aria-label={open ? '閉じる' : '開く'}
                  tabIndex={-1}
                  onClick={(e) => {
                    e.stopPropagation()
                    vm.toggleOpened(node.path)
                  }}
                >
                  <ChevronIcon open={open} />
                </button>
              ) : (
                <span className="folder-tree-toggle" aria-hidden="true" />
              )}
              <span className="folder-tree-icon" aria-hidden="true">
                <FolderIcon open={open} />
              </span>
              <span className="folder-tree-name">{depth === 0 ? 'すべて' : node.label}</span>
              <span className={`folder-tree-count ${node.remaining === 0 ? 'done' : ''}`}>
                {node.remaining === 0 ? '✓' : node.remaining.toLocaleString()}
              </span>
            </div>
          )
        })}
      </div>
      <p className="muted folder-nav-note">数字は、まだ判定していない枚数です。</p>
    </aside>
  )
}
