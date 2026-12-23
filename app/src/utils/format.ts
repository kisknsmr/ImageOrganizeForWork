/** バイト数を人が読める単位にする */
export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

/** Unix 秒をローカル表記の日時にする */
export function formatTimestamp(seconds: number): string {
  if (!seconds) return '-'
  return new Date(seconds * 1000).toLocaleString()
}

/** 場所（フルパス）から、入っているフォルダだけを取り出す */
export function parentFolder(path: string): string {
  const idx = Math.max(path.lastIndexOf('\\'), path.lastIndexOf('/'))
  return idx > 0 ? path.slice(0, idx) : path
}

/** 長い場所を、うしろ 2 つのフォルダ名だけに縮める */
export function shortFolder(folder: string): string {
  const parts = folder.split(/[\\/]/).filter(Boolean)
  return parts.length <= 2 ? folder : `…\\${parts.slice(-2).join('\\')}`
}

/** Unix 秒を「2026/6/5」にする */
export function formatDate(seconds: number): string {
  return seconds ? new Date(seconds * 1000).toLocaleDateString('ja-JP') : '-'
}

/** Unix 秒を「月/日 時:分」にする（移動履歴などの短い表示用） */
export function formatDateTime(ts: number): string {
  const d = new Date(ts * 1000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
