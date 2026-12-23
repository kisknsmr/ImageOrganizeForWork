import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { AnalysisNotice } from '../components/AnalysisNotice'
import { ImportPanel } from '../components/ImportPanel'
import { NextSteps } from '../components/NextSteps'
import { QueryState } from '../components/QueryState'

type StatTileProps = {
  label: string
  value: number
}

function StatTile({ label, value }: StatTileProps) {
  return (
    <article className="kpi-tile">
      <div className="kpi-tile-head">
        <p className="kpi-label">{label}</p>
      </div>
      <p className="stat-value">{value.toLocaleString()}</p>
    </article>
  )
}

export function HomePage() {
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 3000 })
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 3000 })
  const hasError = stats.isError || health.isError
  const ready = !stats.isPending && !health.isPending && !hasError

  return (
    <section className="page">
      <header className="page-header">
        <h2>ホーム（対象フォルダ）</h2>
        <p className="page-subtitle">整理したいフォルダを選んで写真を取り込み、下の「次にやること」から片付けます。</p>
      </header>

      <ImportPanel />

      <QueryState
        isLoading={stats.isPending || health.isPending}
        isError={hasError}
        error={stats.error ?? health.error}
        isEmpty={false}
        loadingMessage="ライブラリ状況を読み込み中..."
      />

      {ready && stats.data && (
        <>
          <AnalysisNotice />
          {stats.data.analyzed > 0 && <NextSteps />}
          <div className="kpi-grid cols-4" aria-label="写真の枚数">
            <StatTile label="登録した写真" value={stats.data.total} />
            <StatTile label="まだ解析していない" value={stats.data.unprocessed} />
            <StatTile label="判定済み" value={stats.data.triaged} />
            <StatTile label="ゴミ箱" value={stats.data.trashed} />
          </div>
        </>
      )}
    </section>
  )
}
