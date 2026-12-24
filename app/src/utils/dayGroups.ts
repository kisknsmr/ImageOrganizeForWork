/** 「まとめて移す」で使う、日ごとのまとめと選択の計算（画面に関係しない部分） */

export type DayGroup<T> = { key: string; day: string | null; photos: T[] }

/** 同じ日の写真を 1 つにまとめる。並びは、もらった順のまま */
export function groupByDay<T extends { day: string | null }>(photos: T[]): DayGroup<T>[] {
  const groups = new Map<string, DayGroup<T>>()
  for (const photo of photos) {
    const key = photo.day ?? 'unknown'
    const group = groups.get(key)
    if (group) group.photos.push(photo)
    else groups.set(key, { key, day: photo.day, photos: [photo] })
  }
  return [...groups.values()]
}

/**
 * 日の選択を、写真の選択に直す。
 * 選ばれた日は写真を全部入れ、外された日は全部外す。一部だけ選んである日は、触っていなければそのまま残す。
 */
export function applyDayPick(
  days: Array<{ key: string; ids: number[] }>,
  selected: ReadonlySet<number>,
  pickedKeys: string[],
): Set<number> {
  const picked = new Set(pickedKeys)
  const next = new Set(selected)
  for (const { key, ids } of days) {
    if (picked.has(key)) ids.forEach((id) => next.add(id))
    else if (ids.every((id) => selected.has(id))) ids.forEach((id) => next.delete(id))
  }
  return next
}

/** 行き先の名前から、もとのフォルダ名を探す言葉を作る（「仕事用」なら「仕事」） */
export function keywordFromName(name: string): string {
  const clean = name.trim().replace(/^_(MY|AI)_/, '')
  return clean.replace(/^(.+?)(の写真|写真|関連|関係|用)$/, '$1').trim()
}

export function dayLabel(day: string | null): string {
  if (!day) return '日付不明'
  return `${day}（${'日月火水木金土'[new Date(`${day}T00:00:00`).getDay()]}）`
}

/** フォルダの場所のうち、最後の名前 */
export function lastSegment(path: string): string {
  if (path === '.' || path === '') return 'ライブラリ直下'
  return path.split(/[\\/]/).filter(Boolean).at(-1) ?? path
}

export type HomeCount = { no: number; path: string; count: number }

/** もとのフォルダごとの枚数（多い順） */
export function homeCounts(photos: Array<{ home: number | null }>, homes: string[]): HomeCount[] {
  const counts = new Map<number, number>()
  for (const { home } of photos) {
    if (home !== null) counts.set(home, (counts.get(home) ?? 0) + 1)
  }
  return [...counts]
    .map(([no, count]) => ({ no, path: homes[no], count }))
    .sort((a, b) => b.count - a.count || a.path.localeCompare(b.path, 'ja'))
}

/** 見本に似ている日から順に並べる（その日の写真の点数の平均） */
export function byAverageScore<T extends { id: number }>(
  days: DayGroup<T>[],
  scores: Record<string, number>,
): DayGroup<T>[] {
  const average = (day: DayGroup<T>) =>
    day.photos.reduce((sum, photo) => sum + (scores[photo.id] ?? 0), 0) / day.photos.length
  return days
    .map((day) => ({ day, score: average(day) }))
    .sort((a, b) => b.score - a.score)
    .map(({ day }) => day)
}
