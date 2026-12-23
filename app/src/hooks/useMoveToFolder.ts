import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { refreshPhotoQueries } from '../utils/photoQueries'

/** 選んだ写真を、選んだフォルダへ移す */
export function useMoveToFolder(onMoved?: () => void) {
  const toast = useToast()
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: ({ ids, folder }: { ids: number[]; folder: string }) => api.batchMoveFile(ids, folder),
    onSuccess: (res, { folder }) => {
      const failed = res.failed_ids.length
      const name = folder.split(/[\\/]/).pop() || folder
      if (failed > 0) toast.warning(`「${name}」へ ${res.moved} 枚を移しました。${failed} 枚は移せませんでした`)
      else toast.success(`${res.moved} 枚を「${name}」へ移しました`)
      onMoved?.()
      refreshPhotoQueries(queryClient)
    },
    onError: (error) => toast.error(getApiErrorMessage(error), '移せませんでした'),
  })
}
