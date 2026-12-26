import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api } from '../api/client'
import { getApiErrorMessage, useToast } from './useToast'

/** 画面を作り直しても 2 回動かさないための印 */
let done = false

/**
 * アプリを開いたときに 1 回だけ、エクスプローラーで足した・移した写真をライブラリへ反映する。
 *
 * 見つからない写真の記録は消さない（外付けドライブや、一時的に外へ出しただけの写真のため）。
 */
export function useAutoScan() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, staleTime: 5000 })
  const job = useQuery({ queryKey: ['scanStatus'], queryFn: api.scanStatus })

  useEffect(() => {
    if (done || !stats.data || !job.data) return
    done = true
    const { root_path: rootPath, total } = stats.data
    // リセットした直後のライブラリを、勝手に取り込み直さない
    if (!rootPath || total === 0 || job.data.running) return
    api
      .scanStart(rootPath, false, true)
      .then(() => queryClient.invalidateQueries({ queryKey: ['scanStatus'] }))
      .catch((err) =>
        toast.show({
          title: 'フォルダの変化を確認できませんでした',
          message: getApiErrorMessage(err),
          variant: 'warning',
        }),
      )
  }, [stats.data, job.data, queryClient, toast])
}
