import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { Spinner } from './Spinner'
import { getApiErrorMessage, useToast } from './useToast'

/**
 * 重複・ピンボケ・類似の画面で、まだ解析していない写真があることを知らせる。
 *
 * これが無いと、解析前なのに「見つかりませんでした」とだけ出て、
 * 問題のある写真が 1 枚も無いように見えてしまう。
 */
export function AnalysisNotice() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, staleTime: 5000 })
  // 完了のお知らせは進捗ドックが出すので、ここでは状態を読むだけにする
  const job = useQuery({
    queryKey: ['scanStatus'],
    queryFn: api.scanStatus,
    refetchInterval: (query) => (query.state.data?.running ? 500 : 3000),
  })

  const start = useMutation({
    mutationFn: api.analyzeStart,
    onSuccess: (res) => {
      if (res.started) toast.success('重複・類似・ピンボケ用の解析を開始しました', '品質解析')
      else toast.info(res.message ?? '解析対象はありません', '品質解析')
      queryClient.invalidateQueries({ queryKey: ['scanStatus'] })
      queryClient.invalidateQueries({ queryKey: ['stats'] })
    },
    onError: (error) => toast.error(getApiErrorMessage(error), '品質解析の開始に失敗しました'),
  })

  const pending = stats.data?.unprocessed ?? 0
  const running = job.data?.running ?? false
  const analyzing = running && job.data?.kind === 'analyze'
  if (pending === 0 && !analyzing) return null

  return (
    <article className="card" role="status">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <p className="muted analyze-note">
          {analyzing
            ? `解析中です（${job.data?.percent ?? 0}%）。終わると、この画面に結果が出ます。`
            : `まだ解析していない写真が ${pending.toLocaleString()} 件あります。下の結果には含まれていません。`}
        </p>
        {!analyzing && (
          <button
            type="button"
            className="button"
            disabled={running || start.isPending}
            onClick={() => start.mutate()}
            title={running ? 'ほかの処理が終わると始められます' : undefined}
          >
            {start.isPending ? <Spinner size={14} inline /> : null}
            解析を始める
          </button>
        )}
      </div>
    </article>
  )
}
