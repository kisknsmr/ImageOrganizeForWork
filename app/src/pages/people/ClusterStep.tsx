import { useState } from 'react'
import { Spinner } from '../../components/Spinner'
import type { PeopleExportMode } from '../../types'
import { isTauri } from '../../utils/env'
import { cleanFolderPath, pickFolderDialog } from '../../utils/folderDialog'
import { MergeDialog } from './MergeDialog'
import { SamePersonDialog } from './SamePersonDialog'
import type { PeopleVM } from './usePeople'

export function ClusterStep({ vm }: { vm: PeopleVM }) {
  const {
    status,
    similarity,
    setSimilarity,
    minFaces,
    setMinFaces,
    mergeSimilar,
    setMergeSimilar,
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
    people,
    refreshPeople,
    busy,
  } = vm
  const [dialog, setDialog] = useState<'merge' | 'same' | null>(null)
  const othersNamed = people.some((p) => p.is_named && !checkedPeople.includes(p))
  return (
    <>
      {dialog === 'merge' && <MergeDialog vm={vm} onClose={() => setDialog(null)} />}
      {dialog === 'same' && (
        <SamePersonDialog
          onClose={() => {
            setDialog(null)
            refreshPeople()
          }}
        />
      )}
      {totalFaces > 0 && (
        <div className="card ctrl-deck">
          {/* ① 顔グルーピング条件 */}
          <div className="ctrl-section">
            <div className="ctrl-section-head">
              <div className="ctrl-section-title-group">
                <span className="ctrl-step-badge">条件</span>
                <h3 className="ctrl-section-title">同一人物グルーピング設定</h3>
              </div>
              <div className="ctrl-section-tools">
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={() => recluster.mutate()}
                >
                  {recluster.isPending ? <Spinner size={14} inline /> : null}
                  この条件で再グルーピング
                </button>
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy || people.length < 2}
                  onClick={() => setDialog('same')}
                  title="よく似ている人を 2 人ずつ並べます。見て「同じ人」「別の人」と答えるだけで、まとめられます"
                >
                  同じ人かも？を確かめる
                </button>
                <button
                  type="button"
                  className="button ghost"
                  disabled={busy || checkedPeople.length === 0 || (checkedPeople.length < 2 && !othersNamed)}
                  onClick={() => setDialog('merge')}
                  title="同じ人が分かれているとき、チェックして 1 人にまとめます。まとめ先は次の画面で選べます"
                >
                  選択 {checkedPeople.length} 人を統合...
                </button>
              </div>
            </div>

            <div className="ctrl-grid cols-2">
              <label
                className="ctrl-field"
                title="高いほど別人が混ざりにくく、低いほど角度違い・メガネ違いも同一人物にまとまります"
              >
                <span className="ctrl-field-label">同一人物の判定の厳しさ</span>
                <div className="ctrl-range-row">
                  <input
                    type="range"
                    min={0.3}
                    max={0.6}
                    step={0.02}
                    value={similarity}
                    onChange={(e) => setSimilarity(Number(e.target.value))}
                  />
                  <span className="ctrl-range-val">{similarity.toFixed(2)}</span>
                </div>
              </label>

              <label className="ctrl-field" title="この回数以上写っている人物だけグループ表示します">
                <span className="ctrl-field-label">表示する最小登場枚数</span>
                <select
                  className="input"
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
            </div>

            <div className="ctrl-toggles">
              <label
                className={`ctrl-toggle-chip ${mergeSimilar ? 'active' : ''}`}
                title="再グルーピングのとき、顔がとてもよく似た組を 1 人にまとめます。同じ写真に何度も一緒に写る組と、「別の人」と答えた組はまとめません。違う人が混ざるときは、外して再グルーピングしてください"
              >
                <input
                  type="checkbox"
                  checked={mergeSimilar}
                  onChange={(e) => setMergeSimilar(e.target.checked)}
                />
                <span>とてもよく似た組は自動で 1 人にまとめる</span>
              </label>
              <label className={`ctrl-toggle-chip ${includeIgnored ? 'active' : ''}`}>
                <input
                  type="checkbox"
                  checked={includeIgnored}
                  onChange={(e) => setIncludeIgnored(e.target.checked)}
                />
                <span>非表示（通行人）も一覧に出す</span>
              </label>
            </div>
          </div>

          {/* ② 人物フォルダ出力 */}
          <div className="ctrl-action-bar">
            <div className="ctrl-section-head">
              <div className="ctrl-section-title-group">
                <span className="ctrl-step-badge action">実行</span>
                <h3 className="ctrl-section-title">出力先フォルダと人物別出力</h3>
              </div>
              <span className="ctrl-dest-hint">
                チェックした人物だけ「{prefix}名前」フォルダへ作成（次回走査から自動除外）
              </span>
            </div>

            <div className="path-action-row">
              <input
                id="people-dest-root"
                type="text"
                className="input"
                value={destRoot}
                onChange={(e) => setDestInput(cleanFolderPath(e.target.value))}
                placeholder="対象フォルダの中の「カテゴリー別」"
                disabled={busy}
                aria-label="人物フォルダの出力先ルート"
              />
              <div className="path-action-btns">
                {isTauri && (
                  <button
                    type="button"
                    className="button ghost btn-fixed-sm"
                    disabled={busy}
                    onClick={async () => {
                      const picked = await pickFolderDialog(destRoot)
                      if (picked) setDestInput(picked)
                    }}
                  >
                    参照...
                  </button>
                )}
                <button
                  type="button"
                  className="button ghost btn-fixed-sm"
                  disabled={!destRoot.trim()}
                  title="出力先フォルダをエクスプローラーで開く"
                  onClick={() => openInExplorer(destRoot)}
                >
                  開く
                </button>
              </div>
            </div>

            <div className="ctrl-exec-row">
              <label className="ctrl-inline-field">
                <span className="ctrl-field-label">出力方式</span>
                <select
                  className="input"
                  value={exportMode}
                  disabled={busy}
                  onChange={(e) => setExportMode(e.target.value as PeopleExportMode)}
                  aria-label="出力方式"
                >
                  <option value="hardlink">NTFS ハードリンク（推奨・追加容量 0）</option>
                  <option value="copy">コピー（原本を残す）</option>
                  <option value="move">移動（原本を移動）</option>
                </select>
              </label>

              <button
                type="button"
                className="button btn-fixed-primary"
                disabled={busy || checkedPeople.length === 0 || !destRoot.trim()}
                onClick={() => runExport(checkedPeople)}
              >
                {exportMutation.isPending || isPeopleExporting ? <Spinner size={14} inline /> : null}
                {isPeopleExporting
                  ? `出力中... (${status.data?.percent ?? 0}%)`
                  : `選択 ${checkedPeople.length} 人を出力（${checkedPhotoCount.toLocaleString()} 枚）`}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
