import { JobControls } from '../JobControls'
import { Spinner } from '../Spinner'
import { isTauri } from '../../utils/env'
import { cleanFolderPath, pickFolderDialog } from '../../utils/folderDialog'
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
  const aiFolders = folders.filter((f) => f.is_ai_folder !== false)
  const regularFolders = folders.filter((f) => f.is_ai_folder === false)
  const needExifWarning = Boolean(exifStats && exifStats.pending > 0 && !isCrossJob)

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
              needExifWarning &&
              exifStats && (
                <button
                  type="button"
                  className={exifPct < 80 ? 'button' : 'button secondary'}
                  disabled={busy}
                  onClick={() => startExifScan.mutate()}
                  title="ライブラリ全写真（AI 未分類を含む）の撮影日時と GPS を高速読み取りすると、引き寄せ漏れがなくなります"
                >
                  {startExifScan.isPending ? <Spinner size={14} inline /> : null}
                  全写真の撮影日時・GPS を取得（残り {exifStats.pending.toLocaleString()} 件）
                </button>
              )
            )}
          </div>
        </div>

        {needExifWarning && exifStats && exifPct < 90 && (
          <p className="cross-exif-notice">
            AI 未分類の画像を含む {exifStats.pending.toLocaleString()} 件の EXIF 撮影日時が未取得です。
            プレビュー時にも近傍写真を自動読み取りしますが、上のボタンで全件取得するとクロス引き寄せの精度が上がります。
          </p>
        )}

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

        {/* 対象フォルダのクイック切替チップ（AI 分類済み / AI 未分類フォルダの両対応） */}
        {folders.length > 0 && (
          <div className="cross-folder-groups">
            {aiFolders.length > 0 && (
              <div className="cross-folder-group">
                <span className="cross-folder-group-label">AI 分類済みフォルダ</span>
                <div className="cross-folder-chips" role="group" aria-label="AI 分類済みフォルダから選択">
                  {aiFolders.map((f) => {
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
              </div>
            )}

            {regularFolders.length > 0 && (
              <div className="cross-folder-group">
                <span className="cross-folder-group-label">AI 未分類フォルダ</span>
                <div className="cross-folder-chips" role="group" aria-label="AI 未分類フォルダから選択">
                  {regularFolders.map((f) => {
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
                        </span>
                      </button>
                    )
                  })}
                </div>
              </div>
            )}
          </div>
        )}

        <div className="path-action-row">
          <input
            type="text"
            className="input"
            value={activeFolder}
            disabled={busy}
            placeholder="深掘りするフォルダを選択（AI 分類済みフォルダ・AI 未分類フォルダどちらも指定可能）"
            onChange={(e) => {
              setSelectedFolder(cleanFolderPath(e.target.value))
              setCheckedEvents({})
            }}
          />
          <div className="path-action-btns">
            {isTauri && (
              <button
                type="button"
                className="button ghost btn-fixed-sm"
                disabled={busy}
                onClick={async () => {
                  const picked = await pickFolderDialog(activeFolder)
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
              className="button ghost btn-fixed-sm"
              disabled={!activeFolder.trim()}
              onClick={() => openInExplorer(activeFolder)}
            >
              開く
            </button>
          </div>
        </div>
      </article>
    </>
  )
}
