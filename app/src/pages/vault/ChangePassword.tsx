import { useState } from 'react'
import { Spinner } from '../../components/Spinner'
import { useToast } from '../../components/useToast'
import { passwordProblem } from './password'
import { PasswordFields } from './PasswordFields'
import { plainError, type VaultVM } from './useVault'

/** パスワードを決め直す（予備の鍵で開いたあとは、自動で出す） */
export function ChangePassword({ vm, onDone, reason }: { vm: VaultVM; onDone: () => void; reason?: string }) {
  const toast = useToast()
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const { changePassword } = vm
  const problem = passwordProblem(password, again)
  return (
    <form
      className="card vault-card"
      onSubmit={(e) => {
        e.preventDefault()
        if (problem) return
        changePassword.mutate(password, {
          onSuccess: () => {
            toast.success('パスワードを変えました。予備の鍵は、前のものがそのまま使えます')
            onDone()
          },
        })
      }}
    >
      <h2 className="section-title">新しいパスワードを決める</h2>
      {reason && <p className="muted">{reason}</p>}
      <PasswordFields password={password} again={again} onPassword={setPassword} onAgain={setAgain} />
      {changePassword.isError && <p className="vault-error">{plainError(changePassword.error)}</p>}
      <div className="row">
        <button type="submit" className="button" disabled={problem !== null || changePassword.isPending}>
          {changePassword.isPending && <Spinner size={14} inline />}
          変える
        </button>
        <button type="button" className="button secondary" onClick={onDone}>
          やめる
        </button>
        {password && problem && <span className="muted">{problem}</span>}
      </div>
    </form>
  )
}
