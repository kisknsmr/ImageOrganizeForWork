import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api } from '../api/client'
import { AnalysisNotice } from '../components/AnalysisNotice'
import { GroupCleaner } from '../components/group-cleaner/GroupCleaner'
import { QueryState } from '../components/QueryState'
import { useJobStatus } from '../components/useJobStatus'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { useDuplicateGroups } from '../hooks/useCleanupQueries'
import { formatFileSize, parentFolder } from '../utils/format'

export function DuplicatesPage() {
  const toast = useToast()
  const { status: job } = useJobStatus()
  const duplicates = useDuplicateGroups()
  const comparing = job.data?.running === true && job.data.kind === 'full_hash'

  const { mutate: startCompare } = useMutation({
    mutationFn: api.duplicatesFullHashStart,
    onSuccess: () => job.refetch(),
    onError: (error) => toast.error(getApiErrorMessage(error), '中身の見比べを始められませんでした'),
  })

  // 最初の判定は、ファイルの先頭と大きさしか見ていない。まだ最後まで比べていない写真があれば、
  // 画面を開いたときに 1 回だけ比べる（終わると JobProgressDock が一覧を取り直す）
  const requested = useRef(false)
  const pending = duplicates.data?.pending_full_hash ?? 0
  const idle = job.data?.running === false
  useEffect(() => {
    if (pending === 0 || !idle || requested.current) return
    requested.current = true
    startCompare()
  }, [pending, idle, startCompare])

  return (
    <section className="page wide cleaner-page">
      <header className="page-header">
        <h2>重複ファイル</h2>
        <p className="page-subtitle">
          中身がまったく同じ写真を 1 組ずつ見て、残す 1 枚を選びます。捨てた写真は「元に戻す」で戻せます。
        </p>
      </header>
      <AnalysisNotice />
      <QueryState
        isLoading={duplicates.isPending}
        isError={duplicates.isError}
        error={duplicates.error}
        isEmpty={false}
        loadingMessage="同じ写真を探しています..."
      />
      {duplicates.isSuccess && (
        <GroupCleaner
          name="duplicates"
          queryKey={['duplicates']}
          groups={duplicates.data.groups}
          emptyMessage="重複した写真は見つかりませんでした。"
          unverifiedNote={
            comparing
              ? `中身を最後まで比べています（${job.data?.current ?? 0} / ${job.data?.total ?? 0}）。終わると、残す 1 枚のおすすめが出ます。`
              : 'この組は、中身を最後まで比べられていません。捨てる写真は、見比べて自分で選んでください。'
          }
          groupMeta={(group) => formatFileSize(group.items[0]?.size ?? 0)}
          itemMeta={(item) => <span title={item.path}>{parentFolder(item.path)}</span>}
        />
      )}
    </section>
  )
}
