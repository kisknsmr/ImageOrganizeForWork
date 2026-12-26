import { useMemo, useState } from 'react'
import type { DragEvent, KeyboardEvent } from 'react'
import { api } from '../api/client'
import { hasFileDrag, readFileDragPayload } from '../hooks/useDraggableFiles'
import { buildFolderTree, filterFolderTree, folderRows } from '../utils/folderTree'
import { ChevronIcon, FolderIcon } from './icons'

type FolderDropPanelProps = {
  folders: string[]
  onDropFiles: (folder: string, ids: number[]) => void
  onFolderCreated?: (path: string) => void
  /** 新規フォルダ作成時の基準パス（表示用のライブラリルートとは別） */
  rootPath?: string
  /** ツリーの起点として畳んで表示するライブラリルート */
  libraryRoot?: string | null
  /** 絶対パス → 直下のファイル数 */
  counts?: Record<string, number>
  title?: string
  hint?: string
  disabled?: boolean
}

export function FolderDropPanel({
  folders,
  onDropFiles,
  onFolderCreated,
  rootPath,
  libraryRoot,
  counts,
  title = 'フォルダへドラッグして移動',
  hint = '画像をここへドラッグするとフォルダへ移動できます。',
  disabled,
}: FolderDropPanelProps) {
  const [overFolder, setOverFolder] = useState<string | null>(null)
  const [filter, setFilter] = useState('')
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set())
  const [creatingFolder, setCreatingFolder] = useState(false)
  const [newFolderName, setNewFolderName] = useState('')
  const [createBusy, setCreateBusy] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const tree = useMemo(
    () => buildFolderTree(folders.map((path) => ({ path, total: counts?.[path] ?? 0, remaining: 0 }))),
    [folders, counts],
  )
  const visibleTree = useMemo(() => filterFolderTree(tree, filter), [tree, filter])

  /*
   * 既定は「展開」。閉じたものだけを覚える方式にすると、フォルダが増えても
   * 勝手に畳まれない。検索中は一致箇所まで必ず辿れるよう常に全開にする。
   */
  const searching = filter.trim().length > 0
  const isExpanded = (path: string) => searching || !collapsed.has(path)

  const rows = useMemo(
    () => folderRows(visibleTree, (node) => searching || !collapsed.has(node.path)),
    [visibleTree, collapsed, searching],
  )

  const toggleNode = (path: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })
  }

  const handleDragOver = (folder: string) => (event: DragEvent<HTMLElement>) => {
    if (disabled) return
    if (!hasFileDrag(event)) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'move'
    if (overFolder !== folder) setOverFolder(folder)
  }

  const handleDragLeave = (folder: string) => (event: DragEvent<HTMLElement>) => {
    if (overFolder !== folder) return
    const related = event.relatedTarget as Node | null
    if (related && (event.currentTarget as Node).contains(related)) return
    setOverFolder(null)
  }

  const handleDrop = (folder: string) => (event: DragEvent<HTMLElement>) => {
    if (disabled) return
    const payload = readFileDragPayload(event)
    setOverFolder(null)
    if (!payload || payload.ids.length === 0) return
    event.preventDefault()
    onDropFiles(folder, payload.ids)
  }

  const resolvePath = (name: string): string => {
    const trimmed = name.trim()
    if (!rootPath) return trimmed
    // スラッシュ・バックスラッシュ両対応でルートパスと結合
    const sep = rootPath.includes('\\') ? '\\' : '/'
    return `${rootPath}${sep}${trimmed.replace(/\//g, sep)}`
  }

  const handleCreateFolder = async () => {
    const name = newFolderName.trim()
    if (!name) return
    setCreateBusy(true)
    setCreateError(null)
    try {
      const result = await api.createFolder(resolvePath(name))
      setNewFolderName('')
      setCreatingFolder(false)
      onFolderCreated?.(result.path)
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : 'フォルダの作成に失敗しました')
    } finally {
      setCreateBusy(false)
    }
  }

  const handleCreateKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') handleCreateFolder()
    if (e.key === 'Escape') {
      setCreatingFolder(false)
      setNewFolderName('')
      setCreateError(null)
    }
  }

  return (
    <aside className={`folder-drop-panel ${disabled ? 'disabled' : ''}`} aria-label="フォルダパネル">
      <header className="folder-drop-header">
        <h3 className="section-title">{title}</h3>
        <p className="muted">{hint}</p>
        {libraryRoot && (
          <p className="folder-root mono" title={libraryRoot}>
            {libraryRoot}
          </p>
        )}
      </header>

      <input
        type="search"
        className="input"
        placeholder="フォルダを検索..."
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        disabled={disabled}
      />

      <div className="folder-drop-list" role="tree" aria-label="フォルダツリー">
        {rows.length === 0 && <p className="muted">該当するフォルダがありません。</p>}
        {rows.map(({ node, depth }) => {
          const hasChildren = node.children.length > 0
          const open = hasChildren && isExpanded(node.path)
          return (
            <div
              key={node.path}
              role="treeitem"
              aria-level={depth + 1}
              aria-expanded={hasChildren ? open : undefined}
              className={`folder-tree-row drop-zone ${overFolder === node.path ? 'over' : ''}`}
              style={{ paddingLeft: 4 + depth * 10 }}
              onDragOver={handleDragOver(node.path)}
              onDragEnter={handleDragOver(node.path)}
              onDragLeave={handleDragLeave(node.path)}
              onDrop={handleDrop(node.path)}
              title={node.path}
            >
              {hasChildren ? (
                <button
                  type="button"
                  className="folder-tree-toggle"
                  onClick={() => toggleNode(node.path)}
                  aria-label={open ? '折りたたむ' : '展開する'}
                  tabIndex={-1}
                >
                  <ChevronIcon open={open} />
                </button>
              ) : (
                <span className="folder-tree-toggle" aria-hidden="true" />
              )}
              <span className="folder-tree-icon" aria-hidden="true">
                <FolderIcon open={open} />
              </span>
              <span className="folder-tree-name">{node.label}</span>
              {node.total > 0 && <span className="folder-tree-count">{node.total}</span>}
            </div>
          )
        })}
      </div>

      <div className="folder-panel-footer">
        {creatingFolder ? (
          <div className="folder-create-form">
            <input
              type="text"
              className="input"
              placeholder={rootPath ? `${rootPath}\\フォルダ名` : 'フォルダの絶対パス'}
              value={newFolderName}
              onChange={(e) => setNewFolderName(e.target.value)}
              onKeyDown={handleCreateKeyDown}
              disabled={createBusy}
              autoFocus
            />
            {createError && <p className="folder-create-error">{createError}</p>}
            <div className="row">
              <button
                className="button"
                onClick={handleCreateFolder}
                disabled={createBusy || !newFolderName.trim()}
              >
                {createBusy ? '作成中...' : '作成'}
              </button>
              <button
                className="button ghost"
                onClick={() => { setCreatingFolder(false); setNewFolderName(''); setCreateError(null) }}
                disabled={createBusy}
              >
                キャンセル
              </button>
            </div>
          </div>
        ) : (
          <button
            className="button ghost folder-create-btn"
            onClick={() => setCreatingFolder(true)}
            disabled={disabled}
          >
            + 新規フォルダ
          </button>
        )}
      </div>
    </aside>
  )
}
