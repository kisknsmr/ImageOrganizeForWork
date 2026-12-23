type SelectAllButtonProps = {
  /** いま選んでいる枚数 */
  selected: number
  onSelectAll: () => void
  onClear: () => void
  disabled?: boolean
}

/** 「全部選ぶ」と「選択をやめる」を 1 つの場所で切り替える（ボタンの位置が動かない） */
export function SelectAllButton({ selected, onSelectAll, onClear, disabled }: SelectAllButtonProps) {
  return (
    <button
      type="button"
      className="button secondary btn-select-all"
      disabled={disabled}
      onClick={selected > 0 ? onClear : onSelectAll}
      title={selected > 0 ? undefined : 'いま表示している写真を全部選びます'}
    >
      {selected > 0 ? '選択をやめる' : '全部選ぶ'}
    </button>
  )
}
