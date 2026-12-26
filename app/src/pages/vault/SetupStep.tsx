import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import { useToast } from '../../components/useToast'
import { passwordProblem } from './password'
import { PasswordFields } from './PasswordFields'
import { plainError, type VaultVM } from './useVault'

/** 最初の 1 回だけ: パスワードを決めて、予備の鍵を控える */
export function SetupStep({ vm }: { vm: VaultVM }) {
  const toast = useToast()
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [kept, setKept] = useState(false)
  const newKey = useQuery({
    queryKey: ['vault-new-key'],
    queryFn: api.vaultNewKey,
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
  })
  const spareKey = newKey.data?.spare_key ?? ''
  const problem =
    passwordProblem(password, again) ?? (kept ? null : '予備の鍵を控えて、チェックを入れてください')

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(spareKey)
      toast.success('予備の鍵をコピーしました。このPC以外の場所にも残してください')
    } catch {
      toast.error('コピーできませんでした。印刷するか、書き写してください')
    }
  }

  return (
    <form
      className="card vault-card"
      onSubmit={(e) => {
        e.preventDefault()
        if (!problem) vm.setup.mutate({ password, spare_key: spareKey })
      }}
    >
      <div>
        <h2 className="section-title">最初に 1 回だけ、鍵を作ります</h2>
        <p className="muted">
          しまった写真は暗号化され、エクスプローラーからも見えなくなります。開くにはパスワードが要ります。
        </p>
      </div>

      <h3 className="vault-step">1. パスワードを決める</h3>
      <PasswordFields password={password} again={again} onPassword={setPassword} onAgain={setAgain} />

      <h3 className="vault-step">2. 予備の鍵を控える</h3>
      <p className="muted">パスワードを忘れたときに使います。この画面でしか見られません。</p>
      <QueryState
        isLoading={newKey.isPending}
        isError={newKey.isError}
        error={newKey.error}
        isEmpty={false}
        loadingMessage="鍵を作っています..."
      />
      {spareKey && (
        <div className="vault-key-sheet">
          <p className="vault-print-only">PhotoSortX 鍵付きフォルダの「予備の鍵」（人に見せないでください）</p>
          <code>{spareKey}</code>
        </div>
      )}
      <div className="row">
        <button type="button" className="button secondary" disabled={!spareKey} onClick={() => void copy()}>
          コピー
        </button>
        <button type="button" className="button secondary" disabled={!spareKey} onClick={() => window.print()}>
          紙に印刷
        </button>
      </div>
      <label className="vault-check">
        <input type="checkbox" checked={kept} onChange={(e) => setKept(e.target.checked)} />
        <span>予備の鍵を、このPC以外の場所に保管しました</span>
      </label>

      <p className="vault-warning">
        パスワードと予備の鍵を<b>両方なくすと、写真は二度と開けません</b>。作った人にも直せません。
      </p>
      {vm.setup.isError && <p className="vault-error">{plainError(vm.setup.error)}</p>}
      <div className="row">
        <button type="submit" className="button" disabled={problem !== null || !spareKey || vm.setup.isPending}>
          {vm.setup.isPending && <Spinner size={14} inline />}
          始める
        </button>
        {problem && <span className="muted">{problem}</span>}
      </div>
    </form>
  )
}
