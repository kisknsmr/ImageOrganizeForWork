import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { getApiErrorMessage, useToast } from './useToast'

/**
 * 現在のライブラリ（root_path）に対して「新規追加された写真だけ」を取り込む差分スキャン。
 * 既存の AI 特徴解析・顔認識・EXIF・判定履歴は一切消さずに、増えた写真だけを DB へ追加する。
 */
export function useIncrementalScan(includeVideos = false) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, staleTime: 5000 })
  const rootPath = stats.data?.root_path ?? null

  const mutation = useMutation({
    mutationFn: () => {
      if (!rootPath) throw new Error('先にライブラリフォルダをスキャンしてください')
      return api.scanStart(rootPath, includeVideos)
    },
    onSuccess: () => {
      toast.info('新規写真の差分スキャンを開始しました（既存解析は保持されます）', '差分スキャン')
      queryClient.invalidateQueries({ queryKey: ['scanStatus'] })
    },
    onError: (err) => {
      toast.error(getApiErrorMessage(err), '差分スキャンの開始に失敗しました')
    },
  })

  return {
    rootPath,
    scanNew: () => mutation.mutate(),
    isPending: mutation.isPending,
  }
}
