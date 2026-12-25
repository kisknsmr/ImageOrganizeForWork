import type { Ref } from 'react'
import { withShift } from '../hooks/useRangeSelect'

type PickBoxProps = {
  checked: boolean
  /** 読み上げ用の名前（例: ファイル名） */
  label: string
  /** 押したとき。shift が押されていたら true */
  onPick: (shift: boolean) => void
  disabled?: boolean
  inputRef?: Ref<HTMLInputElement>
}

/**
 * 写真やカードの左上に置く、選ぶための四角。どのページでも同じ大きさ・同じ押し方にする。
 *
 * 四角を少し外しても選べるように、まわりも押せる範囲にしている（大きさは .pick-box）。
 */
export function PickBox({ checked, label, onPick, disabled = false, inputRef }: PickBoxProps) {
  return (
    <label className="pick-box" title={disabled ? undefined : '押すと選べます'} onClick={(e) => e.stopPropagation()}>
      <input
        ref={inputRef}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        aria-label={`${label} を選ぶ`}
        onChange={(e) => onPick(withShift(e))}
      />
    </label>
  )
}
