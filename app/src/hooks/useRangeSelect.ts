import { useRef, type ChangeEvent } from 'react'
import { pickInRange, type RangePick } from '../utils/rangeSelect'

/** 「全部選ぶ」などに添える説明 */
export const RANGE_HINT = 'Shift を押しながら押すと、前に押した所からまとめて選べます'

/** チェック欄を押したとき、Shift も押されていたか */
export function withShift(event: ChangeEvent<HTMLInputElement>): boolean {
  return (event.nativeEvent as MouseEvent).shiftKey === true
}

type PressEvent = { ctrlKey: boolean; metaKey: boolean; shiftKey: boolean }

/**
 * Shift を押しながらの連続選択。
 *
 * @param order いま並んでいる順番
 * @param selected いま選んでいるもの
 */
export function useRangeSelect<Id>(order: Id[], selected: Id[], onChange: (ids: Id[]) => void) {
  const last = useRef<RangePick<Id> | null>(null)
  const seen = useRef<Id[] | null>(null)

  // 画面に反映される前に続けて押されたら、直前の結果の上に重ねる
  const current = () => (seen.current === selected && last.current ? last.current.result : selected)

  /** 選ぶ・外すを切り替える。shift なら起点からまとめて */
  const pick = (id: Id, shift: boolean) => {
    const next = pickInRange(order, current(), last.current, id, shift)
    last.current = next
    seen.current = selected
    onChange(next.result)
  }
  /** 選ばずに起点だけ決める（写真を押して大きく見たとき） */
  const startFrom = (id: Id) => {
    const now = current()
    last.current = { anchor: id, on: true, base: now, result: now }
    seen.current = selected
  }
  return {
    pick,
    startFrom,
    /**
     * 写真そのものを押したとき（選ぶのは左上の四角）。ふつうは open で大きく見る。
     * Ctrl は 1 枚ずつ、Shift は前に押した写真からまとめて選ぶ。
     */
    press: (id: Id, event: PressEvent, open: () => void, canPick = true) => {
      if (canPick && (event.ctrlKey || event.metaKey || event.shiftKey)) {
        pick(id, event.shiftKey)
      } else {
        startFrom(id)
        open()
      }
    },
  }
}

/** チェックを「番号 → はい・いいえ」の形で持つ画面用。並んでいるもの全部の値を作る */
export function toFlags<Id extends string | number>(order: Id[], ids: Id[]): Record<Id, boolean> {
  const on = new Set(ids)
  return Object.fromEntries(order.map((id) => [id, on.has(id)])) as Record<Id, boolean>
}
