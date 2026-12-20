import { Spinner } from '../../components/Spinner'
import { isTauri } from '../../utils/env'
import { pickFolderDialog } from '../../utils/folderDialog'
import type { AiOrganizeVM } from './useAiOrganize'

export function DiscoverStep({ vm }: { vm: AiOrganizeVM }) {
  const {
    status,
    minScore,
    setMinScore,
    minCategoryCount,
    setMinCategoryCount,
    includeClusters,
    setIncludeClusters,
    onlyUnsorted,
    setOnlyUnsorted,
    includeVideos,
    setIncludeVideos,
    setAiDestInput,
    setAiIncluded,
    newConceptName,
    setNewConceptName,
    newConceptPrompt,
    setNewConceptPrompt,
    showAddConcept,
    setShowAddConcept,
    embeddedCount,
    isAiMoving,
    addConcept,
    aiApply,
    categories,
    aiPrefix,
    selectedAiCategories,
    selectedAiFileCount,
    aiDestRoot,
    runAiApply,
    openInExplorer,
    busy,
  } = vm
  return (
    <>
      {embeddedCount > 0 && (
        <div className="card ai-controls-card">
          <div className="ai-controls-row">
            <label className="ai-control-item" title="高いほど確実な写真だけ分類、低いほど広く拾います">
              <span>信頼度しきい値</span>
              <input
                type="range"
                min={0.16}
                max={0.34}
                step={0.01}
                value={minScore}
                onChange={(e) => setMinScore(Number(e.target.value))}
              />
              <b>{minScore.toFixed(2)}</b>
            </label>

            <label className="ai-control-item" title="この枚数以上あるテーマだけを自動でフォルダ候補にします">
              <span>自動フォルダ化の最小枚数</span>
              <select
                className="input ai-mini-select"
                value={minCategoryCount}
                onChange={(e) => setMinCategoryCount(Number(e.target.value))}
              >
                <option value={1}>1 枚〜（すべて表示）</option>
                <option value={3}>3 枚〜</option>
                <option value={5}>5 枚〜（標準）</option>
                <option value={10}>10 枚〜</option>
                <option value={20}>20 枚〜（大テーマのみ）</option>
                <option value={50}>50 枚〜</option>
              </select>
            </label>

            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={includeClusters}
                onChange={(e) => setIncludeClusters(e.target.checked)}
              />
              <span>未知のまとまりも発掘</span>
            </label>

            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={onlyUnsorted}
                onChange={(e) => setOnlyUnsorted(e.target.checked)}
              />
              <span>未移動のみ対象</span>
            </label>

            <label
              className="ai-check-item"
              title="OFF（推奨）にすると動画をスキップして走査・解析を高速化し、写真フォルダへの動画混在を防ぎます"
            >
              <input
                type="checkbox"
                checked={includeVideos}
                disabled={busy}
                onChange={(e) => setIncludeVideos(e.target.checked)}
              />
              <span>動画も含める</span>
            </label>

            <button
              type="button"
              className="button ghost"
              onClick={() => setShowAddConcept((v) => !v)}
            >
              {showAddConcept ? '閉じる' : '+ 独自カテゴリーを追加'}
            </button>
          </div>

          {showAddConcept && (
            <div className="ai-add-concept-form">
              <input
                type="text"
                className="input"
                placeholder="カテゴリー名（例: キャンプ、釣り、時計、現場写真）"
                value={newConceptName}
                onChange={(e) => setNewConceptName(e.target.value)}
              />
              <input
                type="text"
                className="input"
                placeholder="英語ヒント（任意・精度アップ: 例 camping tent bonfire outdoors）"
                value={newConceptPrompt}
                onChange={(e) => setNewConceptPrompt(e.target.value)}
              />
              <button
                type="button"
                className="button"
                disabled={!newConceptName.trim() || addConcept.isPending}
                onClick={() => addConcept.mutate()}
              >
                {addConcept.isPending ? <Spinner size={14} inline /> : null}
                追加して即再分類
              </button>
            </div>
          )}

          <div className="ai-dest-row">
            <label className="ai-dest-label" htmlFor="ai-dest-root">
              出力先ルート（チェックしたカテゴリーだけ「{aiPrefix}カテゴリー名」フォルダへ移動 · 次回走査から自動除外）
            </label>
            <div className="row" style={{ flex: 1 }}>
              <input
                id="ai-dest-root"
                type="text"
                className="input"
                value={aiDestRoot}
                onChange={(e) => setAiDestInput(e.target.value)}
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
                    if (picked) setAiDestInput(picked)
                  }}
                >
                  参照...
                </button>
              )}
              <button
                type="button"
                className="button ghost"
                disabled={!aiDestRoot.trim()}
                title="出力先フォルダをエクスプローラーで開く"
                onClick={() => openInExplorer(aiDestRoot)}
              >
                フォルダを開く
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={busy || categories.length === 0}
                onClick={() =>
                  setAiIncluded(Object.fromEntries(categories.map((c) => [c.id, true])))
                }
              >
                すべて選択
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={busy || categories.length === 0}
                onClick={() =>
                  setAiIncluded(Object.fromEntries(categories.map((c) => [c.id, false])))
                }
              >
                解除
              </button>
              <button
                type="button"
                className="button"
                disabled={busy || selectedAiCategories.length === 0 || !aiDestRoot.trim()}
                onClick={() => runAiApply(selectedAiCategories)}
              >
                {aiApply.isPending || isAiMoving ? <Spinner size={14} inline /> : null}
                {isAiMoving
                  ? `移動中... (${status.data?.percent ?? 0}%)`
                  : `チェックした ${selectedAiCategories.length} フォルダへ移動（${selectedAiFileCount.toLocaleString()} 枚）`}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
