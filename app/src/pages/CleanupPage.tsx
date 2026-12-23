import { Link } from 'react-router-dom'
import { AnalysisNotice } from '../components/AnalysisNotice'
import { QueryState } from '../components/QueryState'
import { useCleanupSummary } from '../hooks/useCleanupQueries'

export function CleanupPage() {
  const { settings, duplicates, duplicatesNote, blurry, similar, emptyFolders } = useCleanupSummary()

  // 類似と空フォルダは時間がかかるので待たずに、ほかの結果を先に出す
  const isLoading = settings.isPending || blurry.isPending || duplicates.isPending
  const isError = settings.isError || blurry.isError || duplicates.isError || similar.isError

  const cards = [
    {
      to: '/duplicates',
      title: '重複ファイル',
      value: duplicates.data?.groups.length ?? 0,
      unit: '組',
      note: duplicatesNote,
    },
    {
      to: '/blurry',
      title: 'ピンボケ候補',
      value: blurry.data?.available ?? 0,
      unit: '枚',
      note: 'ぼやけている可能性がある写真',
    },
    {
      to: '/similar',
      title: '類似写真',
      value: similar.data?.groups.length ?? null,
      unit: similar.data ? '組' : '数えています',
      note: '見た目がよく似た写真（連写など）',
    },
    {
      to: '/tiny',
      title: '低容量ファイル',
      value: null,
      unit: '大きさを決めて探す',
      note: 'サイズがとても小さいファイル',
    },
    {
      to: '/empty-folders',
      title: '空フォルダ',
      value: emptyFolders.data?.total ?? null,
      unit: emptyFolders.data ? '個' : '数えています',
      note: '中に何も入っていないフォルダ',
    },
  ]

  return (
    <section className="page wide">
      <header className="page-header">
        <h2>掃除・品質チェック</h2>
        <p className="page-subtitle">
          重複・ピンボケ・似た写真や、空のフォルダを見つけて片付けます。カードを押すと詳しい画面へ進みます。
        </p>
      </header>
      <AnalysisNotice />
      <QueryState
        isLoading={isLoading}
        isError={isError}
        error={settings.error ?? blurry.error ?? duplicates.error ?? similar.error}
        isEmpty={false}
        loadingMessage="集計情報を読み込み中..."
      />
      {!isLoading && !isError && (
        <div className="card-grid">
          {cards.map((card) => (
            <Link key={card.to} to={card.to} className="card selectable" style={{ textDecoration: 'none' }}>
              <h3>{card.title}</h3>
              <div>
                <p className="stat-value">{card.value !== null ? card.value.toLocaleString() : '開く →'}</p>
                <p className="kpi-label">{card.unit}</p>
              </div>
              <p className="muted md-body-small">{card.note}</p>
            </Link>
          ))}
        </div>
      )}
      {!isLoading && !isError && (blurry.data?.truncated || similar.data?.truncated) && (
        <article className="card">
          <p className="muted analyze-note">
            一部の集計は上限で打ち切られています（
            {blurry.data?.truncated ? `ぼけ候補 ${blurry.data.available} 件中 ${blurry.data.limit} 件` : ''}
            {blurry.data?.truncated && similar.data?.truncated ? ' / ' : ''}
            {similar.data?.truncated ? `類似判定 ${similar.data.available} 件中 ${similar.data.scanned} 件` : ''}
            ）。実際の件数はこれより多い可能性があります。
          </p>
        </article>
      )}
    </section>
  )
}
