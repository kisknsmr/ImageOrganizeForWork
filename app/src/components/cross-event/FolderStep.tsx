import { JobControls } from '../JobControls'
import { Spinner } from '../Spinner'
import { isTauri } from '../../utils/env'
import { pickFolderDialog } from '../../utils/folderDialog'
import type { CrossEventVM } from './useCrossEvent'

export function FolderStep({ vm }: { vm: CrossEventVM }) {
  const {
    jobData,
    jobKindLabel,
    refetchStatus,
    setSelectedFolder,
    setCheckedEvents,
    folders,
    activeFolder,
    isCrossJob,
    startExifScan,
    openInExplorer,
    exifStats,
    busy,
    exifPct,
  } = vm
  return (
    <>
      <article className="card ai-embed-card">
        <div className="ai-embed-top">
          <div className="ai-embed-info">
            <span className="status-chip">
              <span className="status-dot" />
              撮影日時 × GPS クロス分類
            </span>
            {exifStats && (
              <span className="ai-embed-stat">
                EXIF キャッシュ: <b>{exifStats.scanned.toLocaleString()}</b> /{' '}
                {exifStats.total.toLocaleString()} 件（{exifPct}% · GPS あり{' '}
                {exifStats.with_gps.toLocaleString()} 件）
              </span>
            )}
          </div>

          <div className="row">
            {isCrossJob ? (
              <JobControls paused={jobData?.paused ?? false} onChanged={refetchStatus} />
            ) : (
              exifStats &&
              exifStats.pending > 0 && (
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={() => startExifScan.mutate()}
                  title="ライブラリ全写真の撮影日時と GPS を高速読み取りすると、他フォルダからの引き寄せ精度が上がります"
                >
                  {startExifScan.isPending ? <Spinner size={14} inline /> : null}
                  全写真の撮影日時・GPS を取得（残り {exifStats.pending.toLocaleString()} 件）
                </button>
              )
            )}
          </div>
        </div>

        {isCrossJob && (
          <div className="ai-job-bar">
            <div className="ai-job-bar-meta">
              <span>
                {jobData?.paused ? '一時停止中' : jobKindLabel}: {jobData?.message}
              </span>
              <span>
                {jobData?.percent ?? 0}%
                {(jobData?.total ?? 0) > 0
                  ? ` (${jobData?.current?.toLocaleString()} / ${jobData?.total?.toLocaleString()})`
                  : ''}
              </span>
            </div>
            {(jobData?.percent ?? 0) === 0 ? (
              <progress max={100} />
            ) : (
              <progress value={jobData?.percent ?? 0} max={100} />
            )}
          </div>
        )}

        {/* 分類済みフォルダのクイック切替チップ */}
        {folders.length > 0 && (
          <div className="cross-folder-chips" role="group" aria-label="分類済みフォルダから選択">
            {folders.map((f) => {
              const active = activeFolder.toLowerCase() === f.path.toLowerCase()
              return (
                <button
                  key={f.path}
                  type="button"
                  className={`fchip ${active ? 'active' : ''}`}
                  disabled={busy}
                  onClick={() => {
                    setSelectedFolder(f.path)
                    setCheckedEvents({})
                  }}
                  title={f.path}
                >
                  {f.name}
                  <span className="muted" style={{ marginLeft: 6, fontSize: 11 }}>
                    {f.file_count.toLocaleString()} 枚
                    {f.sub_event_count > 0 ? ` · 済${f.sub_event_count}` : ''}
                  </span>
                </button>
              )
            })}
          </div>
        )}

        <div className="row" style={{ gap: 8 }}>
          <input
            type="text"
            className="input"
            value={activeFolder}
            disabled={busy}
            placeholder="深掘りする分類フォルダを選択（例: F:\03_Media\00 Album\カテゴリー別\_AI_ゴルフ）"
            onChange={(e) => {
              setSelectedFolder(e.target.value)
              setCheckedEvents({})
            }}
          />
          {isTauri && (
            <button
              type="button"
              className="button ghost"
              disabled={busy}
              onClick={async () => {
                const picked = await pickFolderDialog()
                if (picked) {
                  setSelectedFolder(picked)
                  setCheckedEvents({})
                }
              }}
            >
              参照...
            </button>
          )}
          <button
            type="button"
            className="button ghost"
            disabled={!activeFolder.trim()}
            onClick={() => openInExplorer(activeFolder)}
          >
            フォルダを開く
          </button>
        </div>
      </article>
    </>
  )
}
