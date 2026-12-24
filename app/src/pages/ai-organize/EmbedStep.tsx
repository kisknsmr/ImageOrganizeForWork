import { JobControls } from '../../components/JobControls'
import { LibraryTargetBar } from '../../components/LibraryTargetBar'
import { Spinner } from '../../components/Spinner'
import type { AiOrganizeVM } from './useAiOrganize'

export function EmbedStep({ vm }: { vm: AiOrganizeVM }) {
  const {
    status,
    jobRunning,
    jobKindLabel,
    refetchStatus,
    includeVideos,
    aiCaps,
    embeddedCount,
    skippedEmbed,
    excludedVideos,
    totalFiles,
    pendingEmbed,
    embedPct,
    startEmbed,
    busy,
  } = vm
  return (
    <>
      <LibraryTargetBar
        label="分類対象フォルダ"
        includeVideos={includeVideos}
        disabled={busy}
      />
      <article className="card ai-embed-card">
        <div className="ai-embed-top">
          <div className="ai-embed-info">
            <span className="status-chip">
              <span className="status-dot" />
              {aiCaps.data?.accelerator ?? '確認中...'}
            </span>
            <span className="ai-embed-stat">
              AI 特徴解析: <b>{embeddedCount.toLocaleString()}</b> / {totalFiles.toLocaleString()} 件（
              {embedPct}%）
            </span>
            {skippedEmbed > 0 && (
              <span
                className="status-chip"
                title="ディスク上に存在しないファイル・壊れた画像/動画・非画像キャッシュ等のため自動スキップ済み（再スキャンで不在ファイルは整理されます）"
              >
                読込不可・不在スキップ {skippedEmbed.toLocaleString()} 件
              </span>
            )}
            {(aiCaps.data?.embedding_stats.excluded_ai ?? 0) > 0 && (
              <span className="status-chip" title="AI が分類したフォルダ（_AI_）と、自分で作ったフォルダ（_MY_）の写真は対象外です。_AI_ をやり直すときは、設定の「開発者モード」で対象に含められます">
                分類済み・対象外 {(aiCaps.data?.embedding_stats.excluded_ai ?? 0).toLocaleString()} 件
              </span>
            )}
            {!includeVideos && excludedVideos > 0 && (
              <span
                className="status-chip"
                title="高速化＆写真・動画の混在防止のため動画は自動除外しています（必要な場合のみ下の「動画も含める」をON）"
              >
                動画除外 {excludedVideos.toLocaleString()} 件（写真のみ）
              </span>
            )}
            {pendingEmbed > 0 && !jobRunning && (
              <span className="muted" style={{ fontSize: 12 }}>
                未解析 {pendingEmbed.toLocaleString()} 件 · 途中で一時停止しても解析済みの分からすぐ分類できます
              </span>
            )}
          </div>

          <div className="row">
            {jobRunning && (status.data?.kind === 'ai_embed' || status.data?.kind === 'ai_move') ? (
              <JobControls paused={status.data?.paused ?? false} onChanged={refetchStatus} />
            ) : (
              <button
                type="button"
                className="button"
                disabled={busy || !aiCaps.data?.available || pendingEmbed === 0}
                onClick={() => startEmbed.mutate()}
              >
                {startEmbed.isPending ? <Spinner size={14} inline /> : null}
                {embeddedCount > 0 && pendingEmbed > 0
                  ? `残りを解析 (${pendingEmbed.toLocaleString()} 件)`
                  : pendingEmbed === 0 && totalFiles > 0
                    ? 'AI 特徴解析 完了済み'
                    : 'AI 特徴解析を開始'}
              </button>
            )}
          </div>
        </div>

        {jobRunning && (
          <div className="ai-job-bar">
            <div className="ai-job-bar-meta">
              <span>
                {status.data?.paused ? '一時停止中' : jobKindLabel}: {status.data?.message}
              </span>
              <span>
                {status.data?.percent ?? 0}%
                {(status.data?.total ?? 0) > 0
                  ? ` (${status.data?.current?.toLocaleString()} / ${status.data?.total?.toLocaleString()})`
                  : ''}
              </span>
            </div>
            {(status.data?.percent ?? 0) === 0 ? (
              <progress max={100} />
            ) : (
              <progress value={status.data?.percent ?? 0} max={100} />
            )}
          </div>
        )}

        {!jobRunning && totalFiles > 0 && (
          <div className="meter" aria-hidden="true">
            <div className="meter-fill" style={{ width: `${embedPct}%` }} />
          </div>
        )}

        {aiCaps.data && !aiCaps.data.available && (
          <p className="muted analyze-note">
            ONNX CLIP ランタイムが利用できません: {aiCaps.data.error}
          </p>
        )}
      </article>
    </>
  )
}
