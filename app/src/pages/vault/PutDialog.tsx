import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../../api/client'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import { PeopleDialog } from '../people/PeopleDialog'
import { plainError, useVaultStatus } from './useVault'

type PutDialogProps = {
  ids: number[]
  onClose: () => void
  /** しまい始めたとき */
  onStarted: () => void
}

/** しまう前の確認。同じ写真のコピーがどこにあるかを見せてから、しまう */
export function PutDialog({ ids, onClose, onStarted }: PutDialogProps) {
  const queryClient = useQueryClient()
  const state = useVaultStatus(5000).data?.state
  const ready = state === 'closed' || state === 'open'
  const check = useQuery({
    queryKey: ['vault-check', ids],
    queryFn: () => api.vaultCheck(ids),
    enabled: ready,
    gcTime: 0,
    refetchOnWindowFocus: false,
  })
  const put = useMutation({
    mutationFn: () => api.vaultPut(ids),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['scanStatus'] })
      onStarted()
    },
  })

  if (state === 'new' || state === 'missing') {
    return (
      <PeopleDialog title="鍵付きフォルダへしまう" onClose={onClose}>
        <div className="vault-dialog">
          <p>{state === 'new' ? '先に、鍵を作ってください（最初の 1 回だけ）。' : '鍵付きフォルダが見つかりません。'}</p>
          <Link to="/vault" className="button">
            鍵付きフォルダを開く
          </Link>
        </div>
      </PeopleDialog>
    )
  }

  const { count = 0, copies = 0, folders = [] } = check.data ?? {}
  return (
    <PeopleDialog title="鍵付きフォルダへしまう" onClose={onClose}>
      <div className="vault-dialog">
        <QueryState
          isLoading={check.isPending}
          isError={check.isError}
          error={check.error}
          isEmpty={false}
          loadingMessage="同じ写真がほかにないか確認しています..."
        />
        {check.data && (
          <>
            <p>
              <b>{count.toLocaleString()} 枚</b>
              を暗号化してしまいます。正しくしまえたのを確かめてから、元の写真を消します。
            </p>
            {copies > 0 && (
              <div className="vault-copies">
                <p>
                  まったく同じ写真が、ほかに <b>{copies.toLocaleString()} 枚</b>
                  あります。見えてしまわないように、これも消します。
                </p>
                <ul>
                  {folders.map((folder) => (
                    <li key={folder.name}>
                      {folder.name} <span className="muted">{folder.count.toLocaleString()} 枚</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <p className="muted">
              いつでも元の場所へ戻せます{copies > 0 ? '（同じ写真は 1 枚だけ戻ります）' : ''}
              。顔や AI の記録も消えるので、戻したあとは解析し直しになります。
            </p>
          </>
        )}
        {put.isError && <p className="vault-error">{plainError(put.error)}</p>}
        <div className="row vault-dialog-foot">
          <button type="button" className="button secondary" onClick={onClose}>
            やめる
          </button>
          <button
            type="button"
            className="button"
            disabled={!check.data || count === 0 || put.isPending}
            onClick={() => put.mutate()}
          >
            {put.isPending && <Spinner size={14} inline />}
            しまう
          </button>
        </div>
      </div>
    </PeopleDialog>
  )
}
