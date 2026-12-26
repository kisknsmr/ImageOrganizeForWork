import { useState } from 'react'
import { QueryState } from '../components/QueryState'
import { ClosedStep } from './vault/ClosedStep'
import { OpenStep } from './vault/OpenStep'
import { SetupStep } from './vault/SetupStep'
import { useVault } from './vault/useVault'

/** 鍵付きフォルダ。見せたくない写真を暗号化してしまい、パスワードで開く */
export function VaultPage() {
  const vm = useVault()
  const { status, isOpen } = vm
  const [bySpareKey, setBySpareKey] = useState(false)
  const [startOver, setStartOver] = useState(false)
  const state = status.data?.state

  return (
    <section className="page wide vault-page">
      <QueryState
        isLoading={status.isPending}
        isError={status.isError}
        error={status.error}
        isEmpty={false}
        loadingMessage="確認しています..."
      />
      {(state === 'new' || (state === 'missing' && startOver)) && <SetupStep vm={vm} />}
      {state === 'missing' && !startOver && (
        <article className="card vault-card">
          <h2 className="section-title">鍵付きフォルダが見つかりません</h2>
          <p>
            <code>{status.data?.folder}</code>
          </p>
          <p className="muted">
            外付けドライブが外れていないか確かめてください。つなぐと、この画面が自動で変わります。
          </p>
          <div className="row">
            <button type="button" className="button secondary" onClick={() => setStartOver(true)}>
              もう無いので、新しく作る
            </button>
          </div>
        </article>
      )}
      {(state === 'closed' || (state === 'open' && !isOpen)) && (
        <ClosedStep vm={vm} onSpareKeyUsed={() => setBySpareKey(true)} />
      )}
      {isOpen && <OpenStep vm={vm} bySpareKey={bySpareKey} />}
    </section>
  )
}
