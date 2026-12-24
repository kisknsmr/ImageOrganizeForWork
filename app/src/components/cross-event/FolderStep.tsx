import { JobControls } from '../JobControls'
import { Spinner } from '../Spinner'
import { isTauri } from '../../utils/env'
import { pickFolderDialog } from '../../utils/folderDialog'
import { folderGroups } from '../../utils/folderGroups'
import { FolderSelect } from '../FolderSelect'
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
  const chooseFolder = (path: string) => {
    setSelectedFolder(path)
    setCheckedEvents({})
  }
  const { ai, mine, other } = folderGroups(folders)
  const needExifWarning = Boolean(exifStats && exifStats.pending > 0 && !isCrossJob)

  return (
    <>
      <article className="card ai-embed-card">
        <div className="ctrl-field">
          <span className="ctrl-field-label">深掘りするフォルダ</span>
          <div className="path-action-row">
            <FolderSelect
              label="深掘りするフォルダ"
              groups={[ai, mine, other]}
              allowPath
              placeholder="名前で探す（フォルダの場所を貼り付けても選べます）"
              value={activeFolder}
              onChange={chooseFolder}
              disabled={busy}
            />
            <div className="path-action-btns">
              {isTauri && (
                <button
                  type="button"
                  className="button ghost btn-fixed-sm"
                  disabled={busy}
                  title="一覧に無いフォルダを、Windows の画面から選びます"
                  onClick={async () => {
                    const picked = await pickFolderDialog(activeFolder)
                    if (picked) chooseFolder(picked)
                  }}
                >
                  参照...
                </button>
              )}
              <button
                type="button"
                className="button ghost btn-fixed-sm"
                disabled={!activeFolder.trim()}
                title="このフォルダをエクスプローラーで開きます"
                onClick={() => openInExplorer(activeFolder)}
              >
                開く
              </button>
            </div>
          </div>
        </div>

        <div className="ai-embed-top">
          {exifStats && (
            <p className="muted cross-exif-line">
              撮影日時を読み取り済み {exifStats.scanned.toLocaleString()} /{' '}
              {exifStats.total.toLocaleString()} 枚（うち位置情報あり {exifStats.with_gps.toLocaleString()} 枚）
            </p>
          )}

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
      </article>
    </>
  )
}
