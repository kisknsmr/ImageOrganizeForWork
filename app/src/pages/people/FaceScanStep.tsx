import { JobControls } from '../../components/JobControls'
import { LibraryTargetBar } from '../../components/LibraryTargetBar'
import { Spinner } from '../../components/Spinner'
import { HighQualityLine } from './HighQualityLine'
import type { PeopleVM } from './usePeople'

export function FaceScanStep({ vm }: { vm: PeopleVM }) {
  const {
    status,
    jobRunning,
    jobKindLabel,
    refetchStatus,
    includeVideos,
    setIncludeVideos,
    caps,
    startScan,
    people,
    scannedCount,
    totalCount,
    pendingCount,
    totalFaces,
    excludedVideos,
    scanPct,
    busy,
  } = vm
  return (
    <>
      <LibraryTargetBar
        label="顔認識の対象フォルダ"
        includeVideos={includeVideos}
        disabled={busy}
      />
      <article className="card ai-embed-card">
        <div className="ai-embed-top">
          <div className="ai-embed-info">
            <span className="status-chip" title="使用モデル: OpenCV YuNet + SFace">
              <span className="status-dot" />
              顔認識 AI（この PC で動作・無料）
            </span>
            <span className="ai-embed-stat">
              顔スキャン: <b>{scannedCount.toLocaleString()}</b> / {totalCount.toLocaleString()} 件（
              {scanPct}%）
            </span>
            <span className="muted" style={{ fontSize: 12 }}>
              検出 {totalFaces.toLocaleString()} 顔 · {people.length.toLocaleString()} 人グループ
            </span>
            {!includeVideos && excludedVideos > 0 && (
              <span
                className="status-chip"
                title="高速化のため動画は顔スキャンから自動除外しています（必要な場合のみ「動画も含める」をON）"
              >
                動画除外 {excludedVideos.toLocaleString()} 件（写真のみ）
              </span>
            )}
            <label
              className="ai-check-item"
              title="OFF（推奨）にすると動画を開かずに写真だけ高速スキャンします"
            >
              <input
                type="checkbox"
                checked={includeVideos}
                disabled={busy}
                onChange={(e) => setIncludeVideos(e.target.checked)}
              />
              <span>動画も含める</span>
            </label>
          </div>

          <div className="row">
            {jobRunning && (status.data?.kind === 'face_scan' || status.data?.kind === 'people_export') ? (
              <JobControls paused={status.data?.paused ?? false} onChanged={refetchStatus} />
            ) : (
              <button
                type="button"
                className="button"
                disabled={busy || !(caps.data?.available ?? true) || totalCount === 0}
                onClick={() => startScan.mutate()}
              >
                {startScan.isPending ? <Spinner size={14} inline /> : null}
                {scannedCount > 0 && pendingCount > 0
                  ? `残りを顔スキャン (${pendingCount.toLocaleString()} 件)`
                  : pendingCount === 0 && totalCount > 0
                    ? '全件スキャン済（再クラスタリング）'
                    : '顔スキャンを開始'}
              </button>
            )}
          </div>
        </div>

        {totalFaces > 0 && !jobRunning && <HighQualityLine vm={vm} />}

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

        {!jobRunning && totalCount > 0 && (
          <div className="meter" aria-hidden="true">
            <div className="meter-fill" style={{ width: `${scanPct}%` }} />
          </div>
        )}
      </article>
    </>
  )
}
