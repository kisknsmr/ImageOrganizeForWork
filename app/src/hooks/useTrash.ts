import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { refreshPhotoQueries } from '../utils/photoQueries'

/** 「元に戻す」を押すまでの時間を取るため、ふつうの通知より長く出す */
const UNDO_DURATION = 10_000

/**
 * 写真をゴミ箱へ送る。通知の「元に戻す」1 回で元の場所へ戻せるので、毎回の確認は出さない。
 *
 * @param onTrashed 送り終わったあとに呼ぶ（選択を外すなど）
 */
export function useTrash(onTrashed?: () => void) {
  const toast = useToast()
  const queryClient = useQueryClient()

  const restore = useMutation({
    mutationFn: (ids: number[]) => api.batchRestore(ids),
    onSuccess: (res) => {
      if (res.failed_ids.length > 0) {
        toast.warning(`${res.restored} 枚を戻しました。${res.failed_ids.length} 枚は戻せませんでした`)
      } else {
        toast.success(`${res.restored} 枚を元の場所へ戻しました`)
      }
      refreshPhotoQueries(queryClient)
    },
    onError: (error) => toast.error(getApiErrorMessage(error), '元に戻せませんでした'),
  })

  return useMutation({
    mutationFn: (ids: number[]) => api.batchMoveToTrash(ids),
    onSuccess: (res, ids) => {
      const failed = new Set(res.failed_ids)
      const moved = ids.filter((id) => !failed.has(id))
      toast.show({
        message:
          failed.size > 0
            ? `${moved.length} 枚を捨てました。${failed.size} 枚は捨てられませんでした`
            : `${moved.length} 枚を捨てました`,
        variant: failed.size > 0 ? 'warning' : 'success',
        duration: UNDO_DURATION,
        action: moved.length > 0 ? { label: '元に戻す', onClick: () => restore.mutate(moved) } : undefined,
      })
      onTrashed?.()
      refreshPhotoQueries(queryClient)
    },
    onError: (error) => toast.error(getApiErrorMessage(error), '捨てられませんでした'),
  })
}
