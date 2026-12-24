import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { cleanFolderPath } from '../utils/folderDialog'

export type FolderOption = {
  path: string
  label: string
  /** 親フォルダ。同じ名前のフォルダ（Camera など）を見分けるために添える */
  parent?: string
  count: number
  note?: string
}

export type FolderGroup = { title: string; items: FolderOption[] }

type FolderSelectProps = {
  /** 何を選ぶ欄か（読み上げ用） */
  label: string
  groups: FolderGroup[]
  value: string
  onChange: (path: string) => void
  /** 選んだものが一覧に無いとき（場所の貼り付け・新しく作る予定の名前）に出す文字 */
  text?: string
  /** 渡すと、入れた名前で新しいフォルダを作れる */
  onCreate?: (name: string) => void
  /** その名前で作る場所に、もうフォルダがあるか。あるときは「新しく作る」を出さない */
  isTaken?: (name: string) => boolean
  /** フォルダの場所を貼り付けて選べるようにする */
  allowPath?: boolean
  placeholder: string
  disabled?: boolean
}

const samePath = (a: string, b: string) => a.toLowerCase() === b.toLowerCase()
const looksLikePath = (text: string) => /^([a-z]:[\\/]|\\\\)/i.test(text)

/** フォルダを 1 つ選ぶ欄。ふだんは 1 行だけで、押すと一覧が開く。名前で絞り込める */
export function FolderSelect({
  label,
  groups,
  value,
  onChange,
  text,
  onCreate,
  isTaken,
  allowPath = false,
  placeholder,
  disabled,
}: FolderSelectProps) {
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

  const all = groups.flatMap((g) => g.items)
  const current = all.find((f) => samePath(f.path, value))
  const typed = cleanFolderPath(query)
  const isPath = allowPath && looksLikePath(typed)
  const needle = typed.toLowerCase()
  const hit = (f: FolderOption) =>
    (isPath ? f.path : `${f.parent ?? ''} ${f.label}`).toLowerCase().includes(needle)
  const shownGroups = groups
    .map((g) => ({ ...g, items: g.items.filter(hit) }))
    .filter((g) => g.items.length > 0)
  const canCreate = onCreate != null && typed !== '' && !isPath && !isTaken?.(typed)

  const finish = (action: () => void) => {
    action()
    close()
    triggerRef.current?.focus()
  }
  const choose = (path: string) => finish(() => onChange(path))

  // Enter は、一覧のいちばん上に見えているものを選ぶ（「新しく作る」が無ければ、同じ名前を先に選ぶ）
  const onEnter = () => {
    if (isPath) return choose(typed)
    if (!needle) return
    if (canCreate) return finish(() => onCreate(typed))
    const pick = all.find((f) => f.label.toLowerCase() === needle) ?? shownGroups[0]?.items[0]
    if (pick) choose(pick.path)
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
        aria-label={`${label}: ${current?.label ?? (text || value || '未選択')}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        disabled={disabled}
        title={value || undefined}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <span className={`folder-select-name ${current || text || value ? '' : 'empty'}`}>
          {current?.label ?? (text || value || '選んでください')}
        </span>
        {current && (
          <span className="folder-select-meta">
            {current.count.toLocaleString()} 枚{current.note && ` · ${current.note}`}
          </span>
        )}
        <svg className="folder-select-caret" width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M3 5.5 8 11l5-5.5z" fill="currentColor" />
        </svg>
      </button>

      {open && (
        <div className="folder-select-panel" role="dialog" aria-label={`${label}を選ぶ`} onKeyDown={onKeyDown}>
          <input
            type="text"
            className="input folder-select-search"
            value={query}
            autoFocus
            placeholder={placeholder}
            aria-label={placeholder}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== 'Enter' || e.nativeEvent.isComposing) return
              // 選んだあと、同じ Enter がボタンに届いて一覧がまた開くのを防ぐ
              e.preventDefault()
              onEnter()
            }}
          />
          {isPath && (
            <button type="button" className="folder-select-item" onClick={() => choose(typed)}>
              <span className="folder-select-name">この場所を使う</span>
              <span className="folder-select-parent">{typed}</span>
            </button>
          )}
          {canCreate && (
            <button
              type="button"
              className="folder-select-item create"
              onClick={() => finish(() => onCreate(typed))}
            >
              <span className="folder-select-name">＋「{typed}」を新しく作る</span>
            </button>
          )}
          {shownGroups.length > 0 && (
            <div className="folder-select-groups">
              {shownGroups.map((group) => (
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
                      <span className="folder-select-name">{f.label}</span>
                      <span className="folder-select-parent">{f.parent}</span>
                      <span className="folder-select-meta">
                        {f.note && `${f.note} · `}
                        {f.count.toLocaleString()} 枚
                      </span>
                    </button>
                  ))}
                </section>
              ))}
            </div>
          )}
          {shownGroups.length === 0 && !isPath && !canCreate && (
            <p className="muted folder-select-empty">「{query}」に合うフォルダはありません。</p>
          )}
        </div>
      )}
    </div>
  )
}
