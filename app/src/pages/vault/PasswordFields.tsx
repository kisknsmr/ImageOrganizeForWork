import { useState } from 'react'
import { MIN_PASSWORD } from './password'

type Props = {
  password: string
  again: string
  onPassword: (value: string) => void
  onAgain: (value: string) => void
}

/** 新しいパスワードを 2 回入れる欄 */
export function PasswordFields({ password, again, onPassword, onAgain }: Props) {
  const [show, setShow] = useState(false)
  const type = show ? 'text' : 'password'
  return (
    <div className="vault-fields">
      <label>
        <span>パスワード（{MIN_PASSWORD} 文字以上）</span>
        <input
          className="input"
          type={type}
          autoComplete="new-password"
          value={password}
          onChange={(e) => onPassword(e.target.value)}
        />
      </label>
      <label>
        <span>もう一度</span>
        <input
          className="input"
          type={type}
          autoComplete="new-password"
          value={again}
          onChange={(e) => onAgain(e.target.value)}
        />
      </label>
      <label className="vault-check">
        <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
        <span>入れた文字を見せる</span>
      </label>
    </div>
  )
}
