import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import { type TriageAction, useTriageHistory } from '../../components/triageHistoryStore'
import { getApiErrorMessage, useToast } from '../../components/useToast'
import { useDraggableFiles } from '../../hooks/useDraggableFiles'
import type { FileItem } from '../../types'

export function useTriage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { history, pushHistory, popHistory, registerUndoHandler } = useTriageHistory()

  const [lastId, setLastId] = useState(0)
  const [activeStamp, setActiveStamp] = useState<TriageAction | null>(null)
  const [hitKey, setHitKey] = useState<TriageAction | null>(null)
  const [zoomed, setZoomed] = useState(false)
  const [showFolderPanel, setShowFolderPanel] = useState(false)
  const stampTimerRef = useRef<number | null>(null)

  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 5000 })
  const key = useMemo(() => ['triageNext', lastId], [lastId])
  const next = useQuery({ queryKey: key, queryFn: () => api.triageNext(lastId) })
  const current: FileItem | null = next.data?.item ?? null

  const currentInfo = useQuery({
    queryKey: ['fileInfo', current?.id],
    queryFn: () => api.fileInfo(current!.id),
    enabled: current != null,
  })

  // フィルムストリップ用：未トリアージの次候補を取得し先読みする
  const upcomingParams = useMemo(() => {
    const p = new URLSearchParams()
    p.set('page', '1')
    p.set('limit', '12')
    p.set('untriaged_only', 'true')
    return p
  }, [])
  const upcoming = useQuery({
    queryKey: ['triageUpcoming', lastId],
    queryFn: () => api.files(upcomingParams),
  })
  const upcomingItems = useMemo(() => {
    const list = upcoming.data?.items ?? []
    if (!current) return list.slice(0, 10)
    return list.filter((item) => item.id !== current.id).slice(0, 10)
  }, [upcoming.data?.items, current])

  // 次3枚のプレビューをブラウザキャッシュへ先読み
  useEffect(() => {
    upcomingItems.slice(0, 3).forEach((item) => {
      const img = new Image()
      img.src = api.previewUrl(item.id)
    })
  }, [upcomingItems])

  useEffect(() => {
    return () => {
      if (stampTimerRef.current) window.clearTimeout(stampTimerRef.current)
    }
  }, [])

  const folders = useQuery({
    queryKey: ['folders'],
    queryFn: api.folders,
    enabled: showFolderPanel,
  })

  const discarded = useQuery({
    queryKey: ['files', 'discard'],
    queryFn: () => api.filesByTriage('discard'),
  })
  const discardedTotal = discarded.data?.total ?? 0
  const discardedItems = discarded.data?.items ?? []
  const remainingTotal = upcoming.data?.total ?? 0
  const totalCount = stats.data?.total ?? 0
  const triagedCount = stats.data?.triaged ?? 0

  const trashDiscardedMutation = useMutation({
    mutationFn: (ids: number[]) => api.batchMoveToTrash(ids),
    onSuccess: async (res) => {
      const failed = res.failed_ids?.length ?? 0
      if (failed > 0) {
        toast.warning(`ゴミ箱へ: ${res.moved} 件 / 失敗: ${failed} 件`, 'Triage')
      } else {
        toast.success(`Discard した ${res.moved} 件をゴミ箱へ送りました`, 'Triage')
      }
      await discarded.refetch()
      queryClient.invalidateQueries({ queryKey: ['stats'] })
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), 'ゴミ箱移動に失敗しました')
    },
  })

  const trashDiscarded = () => {
    if (!discardedItems.length || trashDiscardedMutation.isPending) return
    const message =
      `Discard 判定した ${discardedItems.length} 件をゴミ箱へ移動します。` +
      (discardedTotal > discardedItems.length
        ? `\n（全 ${discardedTotal} 件のうち先頭 ${discardedItems.length} 件。残りは再実行してください）`
        : '') +
      '\nよろしいですか？'
    if (!window.confirm(message)) return
    trashDiscardedMutation.mutate(discardedItems.map((item) => item.id))
  }

  const triageMutation = useMutation({
    mutationFn: ({ id, action }: { id: number; action: TriageAction | null }) => api.triage(id, action),
    onError: (error) => {
      toast.error(getApiErrorMessage(error), 'トリアージに失敗しました')
    },
  })

  const moveMutation = useMutation({
    mutationFn: ({ ids, folder }: { ids: number[]; folder: string }) => api.batchMoveFile(ids, folder),
    onSuccess: (res, vars) => {
      const folderLabel = vars.folder.split(/[\\/]/).pop() || vars.folder
      if ((res.failed_ids?.length ?? 0) > 0) {
        toast.warning(`移動失敗: ${res.failed_ids.length} 件`, 'Triage')
      } else {
        toast.success(`「${folderLabel}」へ移動しました`, 'Triage')
      }
      if (current) setLastId(current.id)
      queryClient.invalidateQueries({ queryKey: ['stats'] })
      queryClient.invalidateQueries({ queryKey: ['triageUpcoming'] })
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '移動に失敗しました')
    },
  })

  const apply = useCallback(
    async (action: TriageAction) => {
      if (!current || triageMutation.isPending) return
      const target = current
      setZoomed(false)
      setActiveStamp(action)
      setHitKey(action)
      if (stampTimerRef.current) window.clearTimeout(stampTimerRef.current)
      stampTimerRef.current = window.setTimeout(() => {
        setActiveStamp(null)
        setHitKey(null)
      }, 220)
      try {
        await triageMutation.mutateAsync({ id: target.id, action })
        pushHistory({
          id: target.id,
          filename: target.filename,
          action,
          prev: target.triage_status,
        })
        setLastId(target.id)
        queryClient.invalidateQueries({ queryKey: ['stats'] })
        queryClient.invalidateQueries({ queryKey: ['files', 'discard'] })
        queryClient.invalidateQueries({ queryKey: ['triageUpcoming'] })
      } catch {
        // handled by onError
      }
    },
    [current, pushHistory, queryClient, triageMutation],
  )

  const undo = useCallback(async () => {
    if (triageMutation.isPending) return
    const item = history[0]
    if (!item) {
      toast.info('戻せる履歴はありません')
      return
    }
    try {
      await triageMutation.mutateAsync({ id: item.id, action: null })
      popHistory()
      setZoomed(false)
      setLastId(Math.max(0, item.id - 1))
      toast.success(`${item.filename} の判定を取り消しました`, 'Undo')
      queryClient.invalidateQueries({ queryKey: ['stats'] })
      queryClient.invalidateQueries({ queryKey: ['files', 'discard'] })
      queryClient.invalidateQueries({ queryKey: ['triageUpcoming'] })
    } catch {
      // handled by onError
    }
  }, [history, popHistory, queryClient, toast, triageMutation])

  useEffect(() => {
    registerUndoHandler(() => {
      void undo()
    })
    return () => registerUndoHandler(null)
  }, [registerUndoHandler, undo])

  const handleDropToFolder = (folder: string, ids: number[]) => {
    moveMutation.mutate({ ids, folder })
  }

  const handleFolderCreated = () => {
    queryClient.invalidateQueries({ queryKey: ['folders'] })
  }

  const onDragStart = useDraggableFiles(current ? [current.id] : [])

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      const target = ev.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return
      if (ev.code === 'Space' && !ev.repeat) {
        ev.preventDefault()
        setZoomed(true)
        return
      }
      if (ev.key === 'ArrowRight' || ev.key.toLowerCase() === 'd') void apply('keep')
      if (ev.key === 'ArrowLeft' || ev.key.toLowerCase() === 'a') void apply('discard')
      if (ev.key === 'ArrowDown' || ev.key.toLowerCase() === 's') void apply('skip')
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
        ev.preventDefault()
        void undo()
      }
    }
    const onKeyUp = (ev: KeyboardEvent) => {
      if (ev.code === 'Space') setZoomed(false)
    }
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('keyup', onKeyUp)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('keyup', onKeyUp)
    }
  }, [apply, undo])

  const busy = triageMutation.isPending || moveMutation.isPending
  const dimensions =
    currentInfo.data?.width && currentInfo.data?.height
      ? `${currentInfo.data.width} × ${currentInfo.data.height}`
      : null

  return {
    history,
    setLastId,
    activeStamp,
    hitKey,
    zoomed,
    setZoomed,
    showFolderPanel,
    setShowFolderPanel,
    next,
    current,
    currentInfo,
    upcomingItems,
    folders,
    discardedTotal,
    remainingTotal,
    totalCount,
    triagedCount,
    trashDiscardedMutation,
    trashDiscarded,
    apply,
    undo,
    handleDropToFolder,
    handleFolderCreated,
    onDragStart,
    busy,
    dimensions,
  }
}

export type TriageVM = ReturnType<typeof useTriage>
