/** 鍵付きフォルダの状態。new=まだ作っていない / missing=作ったのに見つからない */
export type VaultStatus = {
  state: 'new' | 'closed' | 'open' | 'missing'
  seconds_left?: number
  folder?: string
}

export type VaultItem = {
  id: number
  filename: string
  /** しまう前にあった場所 */
  path: string
  size: number
  mtime: number
  taken_at: number | null
  content_type: string | null
}

export type VaultItems = { items: VaultItem[]; unreadable: number }

/** しまう前の確認。同じ写真が、ほかのフォルダに何枚あるか */
export type VaultCheck = {
  count: number
  copies: number
  folders: { name: string; count: number }[]
}
