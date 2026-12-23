/** 最後にふつうに押した場所（起点）と、そこから選んだ結果 */
export type RangePick<Id> = {
  anchor: Id
  /** 起点を「選んだ」のか「外した」のか。範囲も同じ向きに揃える */
  on: boolean
  /** 範囲を選ぶ前の選択。Shift で押し直したとき、ここからやり直す */
  base: Id[]
  result: Id[]
}

function sameIds<Id>(a: Id[], b: Id[]): boolean {
  if (a.length !== b.length) return false
  const set = new Set(b)
  return a.every((id) => set.has(id))
}

/**
 * 1 枚押したときの、次の選択を決める。
 *
 * Shift つきなら、起点から今の場所までをまとめて起点と同じ向きにする。
 * 起点はそのまま残すので、行き過ぎても押し直せば範囲が縮む（エクスプローラーと同じ）。
 *
 * @param order いま並んでいる順番
 */
export function pickInRange<Id>(
  order: Id[],
  selected: Id[],
  last: RangePick<Id> | null,
  id: Id,
  shift: boolean,
): RangePick<Id> {
  const from = shift && last ? order.indexOf(last.anchor) : -1
  const to = order.indexOf(id)
  if (!last || from < 0 || to < 0) {
    const on = !selected.includes(id)
    const result = on ? [...selected, id] : selected.filter((x) => x !== id)
    return { anchor: id, on, base: result, result }
  }
  // 途中で「全部選ぶ」などが押されていたら、その選択の上に範囲を重ねる
  const base = sameIds(selected, last.result) ? last.base : selected
  const range = new Set(order.slice(Math.min(from, to), Math.max(from, to) + 1))
  const rest = base.filter((x) => !range.has(x))
  return { ...last, base, result: last.on ? [...rest, ...range] : rest }
}
