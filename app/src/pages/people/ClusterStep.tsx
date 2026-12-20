import { Spinner } from '../../components/Spinner'
import type { PeopleExportMode } from '../../types'
import { isTauri } from '../../utils/env'
import { pickFolderDialog } from '../../utils/folderDialog'
import type { PeopleVM } from './usePeople'

export function ClusterStep({ vm }: { vm: PeopleVM }) {
  const {
    status,
    similarity,
    setSimilarity,
    minFaces,
    setMinFaces,
    includeIgnored,
    setIncludeIgnored,
    exportMode,
    setExportMode,
    setDestInput,
    isPeopleExporting,
    recluster,
    exportMutation,
    prefix,
    destRoot,
    checkedPeople,
    checkedPhotoCount,
    totalFaces,
    openInExplorer,
    runExport,
    runMergeChecked,
    busy,
  } = vm
  return (
    <>
      {totalFaces > 0 && (
        <div className="card ai-controls-card">
          <div className="ai-controls-row">
            <label
              className="ai-control-item"
              title="高いほど別人が混ざりにくく、低いほど角度違い・メガネ違いも同一人物にまとまります"
            >
              <span>同一人物の厳しさ</span>
              <input
                type="range"
                min={0.3}
                max={0.6}
                step={0.02}
                value={similarity}
                onChange={(e) => setSimilarity(Number(e.target.value))}
              />
              <b>{similarity.toFixed(2)}</b>
            </label>

            <label className="ai-control-item" title="この回数以上写っている人物だけグループ表示します">
              <span>最小登場数</span>
              <select
                className="input ai-mini-select"
                value={minFaces}
                onChange={(e) => setMinFaces(Number(e.target.value))}
              >
                <option value={1}>1 枚〜（全員表示）</option>
                <option value={2}>2 枚〜（標準）</option>
                <option value={3}>3 枚〜</option>
                <option value={5}>5 枚〜（主要人物のみ）</option>
                <option value={10}>10 枚〜</option>
              </select>
            </label>

            <button
              type="button"
              className="button secondary"
              disabled={busy}
              onClick={() => recluster.mutate()}
            >
              {recluster.isPending ? <Spinner size={14} inline /> : null}
              この条件で再グルーピング
            </button>

            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={includeIgnored}
                onChange={(e) => setIncludeIgnored(e.target.checked)}
              />
              <span>非表示（通行人）も表示</span>
            </label>

            <button
              type="button"
              className="button ghost"
              disabled={busy || checkedPeople.length < 2}
              onClick={runMergeChecked}
              title="同じ人が複数グループに分かれたとき、両方チェックして 1 人に統合します"
            >
              チェックした {checkedPeople.length} 人を統合
            </button>
          </div>

          <div className="ai-dest-row">
            <label className="ai-dest-label" htmlFor="people-dest-root">
              出力先ルート（チェックした人物だけ「{prefix}名前」フォルダへ作成 · 次回走査から自動除外）
            </label>
            <div className="row" style={{ flex: 1 }}>
              <select
                className="input ai-mode-select"
                value={exportMode}
                disabled={busy}
                onChange={(e) => setExportMode(e.target.value as PeopleExportMode)}
                aria-label="出力方式"
              >
                <option value="hardlink">NTFS ハードリンク（推奨・追加容量 0）</option>
                <option value="copy">コピー（原本を残す）</option>
                <option value="move">移動（原本を移動）</option>
              </select>
              <input
                id="people-dest-root"
                type="text"
                className="input"
                value={destRoot}
                onChange={(e) => setDestInput(e.target.value)}
                placeholder="F:\03_Media\00 Album\カテゴリー別"
                disabled={busy}
              />
              {isTauri && (
                <button
                  type="button"
                  className="button ghost"
                  disabled={busy}
                  onClick={async () => {
                    const picked = await pickFolderDialog()
                    if (picked) setDestInput(picked)
                  }}
                >
                  参照...
                </button>
              )}
              <button
                type="button"
                className="button ghost"
                disabled={!destRoot.trim()}
                title="出力先フォルダをエクスプローラーで開く"
                onClick={() => openInExplorer(destRoot)}
              >
                フォルダを開く
              </button>
              <button
                type="button"
                className="button"
                disabled={busy || checkedPeople.length === 0 || !destRoot.trim()}
                onClick={() => runExport(checkedPeople)}
              >
                {exportMutation.isPending || isPeopleExporting ? <Spinner size={14} inline /> : null}
                {isPeopleExporting
                  ? `出力中... (${status.data?.percent ?? 0}%)`
                  : `チェックした ${checkedPeople.length} 人を出力（${checkedPhotoCount.toLocaleString()} 枚）`}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
