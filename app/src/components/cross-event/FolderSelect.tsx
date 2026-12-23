import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import type { CrossFolderCandidate } from '../../types'
import { cleanFolderPath } from '../../utils/folderDialog'

type FolderSelectProps = {
  folders: CrossFolderCandidate[]
  value: string
  onChange: (path: string) => void
  disabled?: boolean
}

const samePath = (a: string, b: string) => a.toLowerCase() === b.toLowerCase()
const looksLikePath = (text: string) => /^([a-z]:[\\/]|\\\\)/i.test(text)

/** 親フォルダの名前。同じ名前のフォルダ（Camera など）を見分けるために添える */
function parentLabel(folder: CrossFolderCandidate): string {
  const parts = folder.name.split(/[\\/]/)
  return parts.length > 1 ? parts.slice(0, -1).join(' › ') : ''
}

/** 深掘りするフォルダを 1 つ選ぶ欄。押すと一覧が開き、名前で絞り込める */
export function FolderSelect({ folders, value, onChange, disabled }: FolderSelectProps) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)

  const close = () => {
    setOpen(false)
    setQuery('')
  }

  useEffect(() => {
    if (!open) return
    const onPointerDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) close()
    }
    window.addEventListener('pointerdown', onPointerDown)
    return () => window.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  const current = folders.find((f) => samePath(f.path, value))
  const typed = cleanFolderPath(query)
  const isPath = looksLikePath(typed)
  const needle = typed.toLowerCase()
  const matched = folders.filter((f) => (isPath ? f.path : f.name).toLowerCase().includes(needle))
  const groups = [
    { title: 'AIで分類したフォルダ', items: matched.filter((f) => f.is_ai_folder !== false) },
    { title: 'まだ分類していないフォルダ', items: matched.filter((f) => f.is_ai_folder === false) },
  ].filter((g) => g.items.length > 0)

  const choose = (path: string) => {
    onChange(path)
    close()
    triggerRef.current?.focus()
  }

  const onKeyDown = (e: ReactKeyboardEvent) => {
    if (e.key === 'Escape') {
      e.stopPropagation()
      close()
      triggerRef.current?.focus()
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const stops = Array.from(
        rootRef.current?.querySelectorAll<HTMLElement>('.folder-select-search, .folder-select-item') ?? [],
      )
      const at = stops.indexOf(document.activeElement as HTMLElement)
      stops[Math.min(stops.length - 1, Math.max(0, at + (e.key === 'ArrowDown' ? 1 : -1)))]?.focus()
    }
  }

  return (
    <div className="folder-select" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="folder-select-trigger"
        aria-haspopup="dialog"
        aria-expanded={open}
        disabled={disabled}
        title={value || undefined}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <span className="folder-select-name">
          {current?.theme_label ?? (value || 'フォルダを選んでください')}
        </span>
        {current && (
          <span className="folder-select-meta">
            {current.file_count.toLocaleString()} 枚
            {current.sub_event_count > 0 && ` · まとめ済み ${current.sub_event_count}`}
          </span>
        )}
        <svg className="folder-select-caret" width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M3 5.5 8 11l5-5.5z" fill="currentColor" />
        </svg>
      </button>

      {open && (
        <div
          className="folder-select-panel"
          role="dialog"
          aria-label="深掘りするフォルダを選ぶ"
          onKeyDown={onKeyDown}
        >
          <input
            type="text"
            className="input folder-select-search"
            value={query}
            autoFocus
            placeholder="名前で探す（フォルダの場所を貼り付けても選べます）"
            aria-label="フォルダを名前で探す"
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== 'Enter' || e.nativeEvent.isComposing) return
              // 選んだあと、同じ Enter がボタンに届いて一覧がまた開くのを防ぐ
              e.preventDefault()
              if (isPath) choose(typed)
              else if (needle && groups.length > 0) choose(groups[0].items[0].path)
            }}
          />
          {isPath && (
            <button type="button" className="folder-select-item" onClick={() => choose(typed)}>
              <span className="folder-select-name">この場所を使う</span>
              <span className="folder-select-parent">{typed}</span>
            </button>
          )}
          {groups.length > 0 ? (
            <div className="folder-select-groups">
              {groups.map((group) => (
                <section key={group.title} aria-label={group.title}>
                  <p className="folder-select-title">
                    {group.title}
                    <span>{group.items.length}</span>
                  </p>
                  {group.items.map((f) => (
                    <button
                      key={f.path}
                      type="button"
                      className={`folder-select-item ${samePath(f.path, value) ? 'active' : ''}`}
                      aria-current={samePath(f.path, value)}
                      title={f.path}
                      onClick={() => choose(f.path)}
                    >
                      <span className="folder-select-name">{f.theme_label}</span>
                      <span className="folder-select-parent">{parentLabel(f)}</span>
                      <span className="folder-select-meta">
                        {f.sub_event_count > 0 && `まとめ済み ${f.sub_event_count} · `}
                        {f.file_count.toLocaleString()} 枚
                      </span>
                    </button>
                  ))}
                </section>
              ))}
            </div>
          ) : (
            !isPath && <p className="muted folder-select-empty">「{query}」に合うフォルダはありません。</p>
          )}
        </div>
      )}
    </div>
  )
}
