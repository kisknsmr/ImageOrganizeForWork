import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect } from 'react'
import { api } from '../../api/client'
import type { VaultItem, VaultStatus } from '../../types'

const STATUS_KEY = ['vault-status']
const TOKEN_KEY = ['vault-token']
const ITEMS_KEY = ['vault-items']
/** さわったことを、この間隔より細かくは伝えない */
const TOUCH_EVERY = 20_000
const NO_ITEMS: VaultItem[] = []

/** 失敗の文から、末尾の (HTTP 403) などを取る */
export const plainError = (error: unknown) =>
  (error instanceof Error ? error.message : '').replace(/ \(HTTP \d+\)$/, '')

export function useVaultStatus(every: number) {
  return useQuery({
    queryKey: STATUS_KEY,
    queryFn: api.vaultStatus,
    refetchInterval: every,
    // 最小化している間に閉じたのに、戻した瞬間だけ写真が見える、ということが無いように
    refetchIntervalInBackground: true,
  })
}

/** 鍵付きフォルダの画面: 開け閉めと、自動で閉じるまでの見張り */
export function useVault() {
  const queryClient = useQueryClient()
  const status = useVaultStatus(3000)
  // 開いたときにもらう合い札。ほかのページへ行って戻っても使えるように、画面のメモリにだけ置く
  const token = useQuery<string | null>({
    queryKey: TOKEN_KEY,
    queryFn: () => null,
    enabled: false,
    initialData: null,
    gcTime: Infinity,
  }).data
  const isOpen = status.data?.state === 'open' && token !== null

  const setStatus = useCallback(
    (next: VaultStatus) => queryClient.setQueryData(STATUS_KEY, next),
    [queryClient],
  )
  const forget = useCallback(() => {
    queryClient.setQueryData(TOKEN_KEY, null)
    queryClient.removeQueries({ queryKey: ITEMS_KEY })
  }, [queryClient])

  const items = useQuery({
    queryKey: [...ITEMS_KEY, token],
    queryFn: () => api.vaultItems(token ?? ''),
    enabled: isOpen,
    gcTime: 0,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  })

  // 時間がたって閉じたら、画面からも消す
  const state = status.data?.state
  useEffect(() => {
    if (state !== undefined && state !== 'open') forget()
  }, [state, forget])

  // さわっている間は、閉じないようにする
  useEffect(() => {
    if (!isOpen || token === null) return undefined
    let last = Date.now()
    const onUse = () => {
      if (Date.now() - last < TOUCH_EVERY) return
      last = Date.now()
      api
        .vaultTouch(token)
        .then(setStatus)
        .catch(() => queryClient.invalidateQueries({ queryKey: STATUS_KEY }))
    }
    const events = ['pointermove', 'pointerdown', 'keydown', 'wheel']
    for (const name of events) window.addEventListener(name, onUse, { capture: true, passive: true })
    return () => {
      for (const name of events) window.removeEventListener(name, onUse, { capture: true })
    }
  }, [isOpen, token, setStatus, queryClient])

  const onOpened = async ({ token: next }: { token: string }) => {
    await queryClient.cancelQueries({ queryKey: STATUS_KEY })
    queryClient.setQueryData(TOKEN_KEY, next)
    setStatus({ state: 'open' })
  }
  const setup = useMutation({ mutationFn: api.vaultSetup, onSuccess: onOpened })
  const open = useMutation({ mutationFn: api.vaultOpen, onSuccess: onOpened })
  const close = useMutation({
    mutationFn: api.vaultClose,
    onMutate: async () => {
      // 押した瞬間に消す（返事を待たない）
      await queryClient.cancelQueries({ queryKey: STATUS_KEY })
      setStatus({ state: 'closed' })
    },
  })
  const changePassword = useMutation({
    mutationFn: (password: string) => api.vaultPassword(token ?? '', password),
  })

  return {
    status,
    token,
    isOpen,
    itemsQuery: items,
    items: items.data?.items ?? NO_ITEMS,
    unreadable: items.data?.unreadable ?? 0,
    setup,
    open,
    close,
    changePassword,
  }
}

export type VaultVM = ReturnType<typeof useVault>
