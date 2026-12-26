import { Link } from 'react-router-dom'
import { CrossEventPanel } from '../components/CrossEventPanel'
import { RecentMoves } from '../components/RecentMoves'
import { useAiOrganize } from './ai-organize/useAiOrganize'
import { EmbedStep } from './ai-organize/EmbedStep'
import { DiscoverStep } from './ai-organize/DiscoverStep'
import { CategoryGridStep } from './ai-organize/CategoryGridStep'
import { PlacesStep } from './ai-organize/PlacesStep'
import { TimeGroupsTab } from './ai-organize/TimeGroupsTab'

export function AiOrganizePage() {
  const vm = useAiOrganize()
  const { status, jobRunning, jobKindLabel, refetchStatus, tab, setTab } = vm
  const recentMoves = (
    <RecentMoves
      batches={vm.recentBatches}
      disabled={vm.busy}
      onUndo={(batchId) => vm.undoBatch.mutate(batchId)}
      onOpen={vm.openInExplorer}
      initial={tab === 'time' ? 1 : 3}
    />
  )

  return (
    <section className="page wide ai-page">
      <header className="page-header ai-header-row">
        <div>
          <h2>AI 自動分類</h2>
          <p className="page-subtitle">
            AI が写真の内容と、撮った日・場所を見て、フォルダの候補を作ります。
          </p>
        </div>
        <div className="row">
          <div className="view-mode-group" role="tablist" aria-label="分類方式">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'ai'}
              className={`view-mode-button ${tab === 'ai' ? 'active' : ''}`}
              onClick={() => setTab('ai')}
            >
              AI カテゴリー自動発見
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'cross'}
              className={`view-mode-button ${tab === 'cross' ? 'active' : ''}`}
              onClick={() => setTab('cross')}
            >
              イベント深掘り（クロス）
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'time'}
              className={`view-mode-button ${tab === 'time' ? 'active' : ''}`}
              onClick={() => setTab('time')}
            >
              日時イベントまとめ
            </button>
          </div>
          <Link to="/ai-review" className="button secondary">
            分類結果を確認・戻す
          </Link>
        </div>
      </header>

      {tab === 'cross' ? (
        <CrossEventPanel
          initialFolder={vm.crossFolder}
          jobData={status.data}
          jobRunning={jobRunning}
          jobKindLabel={jobKindLabel}
          refetchStatus={refetchStatus}
        />
      ) : tab === 'ai' ? (
        <>
          {/* Step 1: AI 特徴解析ステータス & GPU 実行コントロール */}
          <EmbedStep vm={vm} />

          {/* Step 2: 自動発見パラメーター & 出力先 & 一括適用バー */}
          <DiscoverStep vm={vm} />

          {/* よく行く場所に名前を付ける */}
          <PlacesStep vm={vm} />

          {/* Step 3: 発見されたカテゴリーフォルダ候補グリッド */}
          <CategoryGridStep vm={vm} />

          {/* Step 4: 移動履歴＆ワンクリック Undo */}
          {recentMoves}
        </>
      ) : (
        <TimeGroupsTab vm={vm} history={recentMoves} />
      )}
    </section>
  )
}
