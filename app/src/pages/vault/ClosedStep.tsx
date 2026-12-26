import { useState } from 'react'
import { LockIcon } from '../../components/icons'
import { Spinner } from '../../components/Spinner'
import { plainError, type VaultVM } from './useVault'

/** ふだん: 閉じている。枚数も名前も出さない */
export function ClosedStep({ vm, onSpareKeyUsed }: { vm: VaultVM; onSpareKeyUsed: () => void }) {
  const [bySpareKey, setBySpareKey] = useState(false)
  const [text, setText] = useState('')
  const { open } = vm

  return (
    <form
      className="card vault-card vault-closed"
      onSubmit={(e) => {
        e.preventDefault()
        if (!text || open.isPending) return
        open.mutate(bySpareKey ? { spare_key: text } : { password: text }, {
          onSuccess: () => {
            if (bySpareKey) onSpareKeyUsed()
          },
          onError: () => {
            if (!bySpareKey) setText('')
          },
        })
      }}
    >
      <span className="vault-lock" aria-hidden="true">
        <LockIcon size={44} />
      </span>
      <h2 className="section-title">閉じています</h2>
      <label className="vault-open-field">
        <span>{bySpareKey ? '予備の鍵（AGE-SECRET-KEY- で始まる文字）' : 'パスワード'}</span>
        <input
          key={bySpareKey ? 'spare' : 'password'}
          className="input"
          type={bySpareKey ? 'text' : 'password'}
          autoComplete="off"
          spellCheck={false}
          autoFocus
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      {open.isError && (
        <p className="vault-error" role="alert">
          {plainError(open.error)}
        </p>
      )}
      <button type="submit" className="button" disabled={!text || open.isPending}>
        {open.isPending && <Spinner size={14} inline />}
        {open.isPending ? '確かめています...' : '開く'}
      </button>
      <button
        type="button"
        className="button ghost"
        onClick={() => {
          setBySpareKey((v) => !v)
          setText('')
          open.reset()
        }}
      >
        {bySpareKey ? 'パスワードで開く' : 'パスワードを忘れた（予備の鍵で開く）'}
      </button>
    </form>
  )
}
