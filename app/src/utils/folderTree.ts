/** フォルダの一覧（フルパスと枚数）を、開いたり閉じたりできる木の形に直す計算（画面に関係しない部分） */

export type FolderCount = {
  path: string
  /** このフォルダに直接入っている枚数 */
  total: number
  /** そのうち、まだ判定していない枚数 */
  remaining: number
}

export type FolderNode = {
  /** フルパス */
  path: string
  /** 表示名。中間フォルダをまとめた場合は「a\b」のようにつなげる */
  label: string
  /** このフォルダに直接入っている分 */
  own: { total: number; remaining: number }
  /** 中のフォルダも含めた枚数 */
  total: number
  remaining: number
  children: FolderNode[]
}

export type FolderRow = { node: FolderNode; depth: number }

type RawNode = { seg: string; path: string; total: number; remaining: number; children: Map<string, RawNode> }

const splitPath = (path: string) => path.split(/[\\/]/).filter(Boolean)

export const samePath = (a: string, b: string) => a.toLowerCase() === b.toLowerCase()

/** path が folder そのものか、その中にあるか */
export function isInside(path: string, folder: string): boolean {
  const inner = splitPath(path.toLowerCase())
  return splitPath(folder.toLowerCase()).every((seg, i) => inner[i] === seg)
}

/**
 * フルパスの一覧を木に組み直す。
 *
 * フルパスをそのまま 1 行ずつ並べると、先頭の共通部分だけが見えて、どのフォルダなのか区別できなくなる。
 * root を渡すと、その 1 つ下からの木にする（いちばん上は root 自身）。
 */
export function buildFolderTree(folders: FolderCount[], root?: string | null): FolderNode[] {
  if (folders.length === 0) return []
  const sep = folders.some((f) => f.path.includes('\\')) ? '\\' : '/'
  const top: RawNode = { seg: '', path: '', total: 0, remaining: 0, children: new Map() }

  for (const folder of folders) {
    // POSIX の「/」始まりは、分けると先頭が落ちるので戻す
    let path = folder.path.startsWith('/') ? sep : ''
    let node = top
    splitPath(folder.path).forEach((seg, i) => {
      path = i === 0 ? `${path}${seg}` : `${path}${sep}${seg}`
      let child = node.children.get(seg)
      if (!child) {
        child = { seg, path, total: 0, remaining: 0, children: new Map() }
        node.children.set(seg, child)
      }
      node = child
    })
    node.total += folder.total
    node.remaining += folder.remaining
  }

  const convert = (raw: RawNode, mergeChain: boolean): FolderNode => {
    // 写真が無く、中にフォルダが 1 つだけのフォルダは 1 行にまとめる
    let label = raw.seg
    let at = raw
    while (mergeChain && at.children.size === 1 && at.total === 0) {
      at = [...at.children.values()][0]
      label = `${label}${sep}${at.seg}`
    }
    const children = convertAll(at)
    return {
      path: at.path,
      label,
      own: { total: at.total, remaining: at.remaining },
      total: children.reduce((sum, c) => sum + c.total, at.total),
      remaining: children.reduce((sum, c) => sum + c.remaining, at.remaining),
      children,
    }
  }
  const convertAll = (raw: RawNode) =>
    [...raw.children.values()].sort((a, b) => a.seg.localeCompare(b.seg, 'ja')).map((c) => convert(c, true))

  if (root) {
    let node: RawNode | undefined = top
    for (const seg of splitPath(root)) {
      node = [...(node?.children.values() ?? [])].find((c) => samePath(c.seg, seg))
    }
    if (node) return [convert(node, false)]
  }
  // いちばん上の行は、ドライブ名まで含めたフルパスを見せる
  return convertAll(top).map((node) => ({ ...node, label: node.path }))
}

/** 言葉に合うフォルダと、そこまでの道すじだけを残す */
export function filterFolderTree(nodes: FolderNode[], word: string): FolderNode[] {
  const needle = word.trim().toLowerCase()
  if (!needle) return nodes
  const walk = (node: FolderNode): FolderNode | null => {
    // 自分が合ったら、中のフォルダはそのまま残す
    if (node.label.toLowerCase().includes(needle)) return node
    const children = node.children.map(walk).filter((n) => n !== null)
    return children.length > 0 ? { ...node, children } : null
  }
  return nodes.map(walk).filter((n) => n !== null)
}

/** 開いている所だけを、上から順の行にする */
export function folderRows(nodes: FolderNode[], isOpen: (node: FolderNode) => boolean): FolderRow[] {
  const rows: FolderRow[] = []
  const walk = (node: FolderNode, depth: number) => {
    rows.push({ node, depth })
    if (isOpen(node)) node.children.forEach((child) => walk(child, depth + 1))
  }
  nodes.forEach((node) => walk(node, 0))
  return rows
}

/** 一覧の順で、次に見るフォルダ。まだ判定していない写真が直接入っていて、今のフォルダの外にあるもの */
export function nextFolder(nodes: FolderNode[], current: string): FolderNode | null {
  const all = folderRows(nodes, () => true).map((row) => row.node)
  const at = all.findIndex((node) => samePath(node.path, current))
  const waiting = (node: FolderNode) => node.own.remaining > 0 && !isInside(node.path, current)
  return all.slice(at + 1).find(waiting) ?? all.slice(0, Math.max(at, 0)).find(waiting) ?? null
}
