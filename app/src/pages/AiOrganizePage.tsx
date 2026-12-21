import { Link } from 'react-router-dom'
import { CrossEventPanel } from '../components/CrossEventPanel'
import { useAiOrganize } from './ai-organize/useAiOrganize'
import { EmbedStep } from './ai-organize/EmbedStep'
import { DiscoverStep } from './ai-organize/DiscoverStep'
import { CategoryGridStep } from './ai-organize/CategoryGridStep'
import { MoveHistoryStep } from './ai-organize/MoveHistoryStep'
import { TimeGroupsTab } from './ai-organize/TimeGroupsTab'

export function AiOrganizePage() {
  const vm = useAiOrganize()
  const { status, jobRunning, jobKindLabel, refetchStatus, tab, setTab } = vm

  return (
    <section className="page wide ai-page">
      <header className="page-header ai-header-row">
        <div>
          <h2>自動カテゴリー分類（AI）</h2>
          <p className="page-subtitle">
            写真の中身をローカル AI で解析し、ゴルフ・食事・旅行などの多いテーマや未知のまとまりを自動でカテゴリーフォルダ候補化します。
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

          {/* Step 3: 発見されたカテゴリーフォルダ候補グリッド */}
          <CategoryGridStep vm={vm} />

          {/* Step 4: 移動履歴＆ワンクリック Undo */}
          <MoveHistoryStep vm={vm} />
        </>
      ) : (
        /* 既存: 日時イベントまとめタブ */
        <>
          <TimeGroupsTab vm={vm} />
        </>
      )}
    </section>
  )
}
