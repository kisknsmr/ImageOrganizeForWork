import { RANGE_HINT } from '../hooks/useRangeSelect'

type SelectAllButtonProps = {
  /** いま選んでいる枚数 */
  selected: number
  onSelectAll: () => void
  onClear: () => void
  disabled?: boolean
  /** 「全部選ぶ」が何を選ぶか。省くと「いま表示しているもの」 */
  hint?: string
}

/** 「全部選ぶ」と「選択をやめる」を 1 つの場所で切り替える（ボタンの位置が動かない） */
export function SelectAllButton({ selected, onSelectAll, onClear, disabled, hint }: SelectAllButtonProps) {
  return (
    <button
      type="button"
      className="button secondary btn-select-all"
      disabled={disabled}
      onClick={selected > 0 ? onClear : onSelectAll}
      title={selected > 0 ? RANGE_HINT : `${hint ?? 'いま表示しているものを全部選びます。'}${RANGE_HINT}`}
    >
      {selected > 0 ? '選択をやめる' : '全部選ぶ'}
    </button>
  )
}
