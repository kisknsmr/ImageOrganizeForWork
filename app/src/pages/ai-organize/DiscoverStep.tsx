import { Spinner } from '../../components/Spinner'
import { isTauri } from '../../utils/env'
import { cleanFolderPath, pickFolderDialog } from '../../utils/folderDialog'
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
        <div className="card ctrl-deck">
          {/* ① カテゴリー抽出フィルター */}
          <div className="ctrl-section">
            <div className="ctrl-section-head">
              <div className="ctrl-section-title-group">
                <span className="ctrl-step-badge">条件</span>
                <h3 className="ctrl-section-title">カテゴリー抽出フィルター</h3>
              </div>
              <div className="ctrl-section-tools">
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setShowAddConcept((v) => !v)}
                >
                  {showAddConcept ? '追加フォームを閉じる' : '+ 独自カテゴリーを追加'}
                </button>
              </div>
            </div>

            <div className="ctrl-grid cols-2">
              <label className="ctrl-field" title="高いほど確実な写真だけ分類、低いほど広く拾います">
                <span className="ctrl-field-label">分類の厳しさ（信頼度しきい値）</span>
                <div className="ctrl-range-row">
                  <input
                    type="range"
                    min={0.16}
                    max={0.34}
                    step={0.01}
                    value={minScore}
                    onChange={(e) => setMinScore(Number(e.target.value))}
                  />
                  <span className="ctrl-range-val">{minScore.toFixed(2)}</span>
                </div>
              </label>

              <label className="ctrl-field" title="この枚数以上あるテーマだけを自動でフォルダ候補にします">
                <span className="ctrl-field-label">フォルダ化する最小枚数</span>
                <select
                  className="input"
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
            </div>

            <div className="ctrl-toggles" role="group" aria-label="抽出オプション">
              <label className={`ctrl-toggle-chip ${includeClusters ? 'active' : ''}`}>
                <input
                  type="checkbox"
                  checked={includeClusters}
                  onChange={(e) => setIncludeClusters(e.target.checked)}
                />
                <span>未知のまとまりも発掘</span>
              </label>

              <label className={`ctrl-toggle-chip ${onlyUnsorted ? 'active' : ''}`}>
                <input
                  type="checkbox"
                  checked={onlyUnsorted}
                  onChange={(e) => setOnlyUnsorted(e.target.checked)}
                />
                <span>未移動の写真のみ対象</span>
              </label>

              <label
                className={`ctrl-toggle-chip ${includeVideos ? 'active' : ''}`}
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
          </div>

          {/* ② 出力先・一括移動実行 */}
          <div className="ctrl-action-bar">
            <div className="ctrl-section-head">
              <div className="ctrl-section-title-group">
                <span className="ctrl-step-badge action">実行</span>
                <h3 className="ctrl-section-title">出力先フォルダと一括移動</h3>
              </div>
              <span className="ctrl-dest-hint">
                チェックした分だけ「{aiPrefix}カテゴリー名」フォルダへ移動（次回走査から自動除外）
              </span>
            </div>

            <div className="path-action-row">
              <input
                id="ai-dest-root"
                type="text"
                className="input"
                value={aiDestRoot}
                onChange={(e) => setAiDestInput(cleanFolderPath(e.target.value))}
                placeholder="F:\03_Media\00 Album\カテゴリー別"
                disabled={busy}
                aria-label="出力先ルートフォルダ"
              />
              <div className="path-action-btns">
                {isTauri && (
                  <button
                    type="button"
                    className="button ghost btn-fixed-sm"
                    disabled={busy}
                    onClick={async () => {
                      const picked = await pickFolderDialog(aiDestRoot)
                      if (picked) setAiDestInput(picked)
                    }}
                  >
                    参照...
                  </button>
                )}
                <button
                  type="button"
                  className="button ghost btn-fixed-sm"
                  disabled={!aiDestRoot.trim()}
                  title="出力先フォルダをエクスプローラーで開く"
                  onClick={() => openInExplorer(aiDestRoot)}
                >
                  開く
                </button>
              </div>
            </div>

            <div className="ctrl-exec-row">
              <div className="ctrl-select-btns">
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
                  className="button ghost"
                  disabled={busy || selectedAiCategories.length === 0}
                  onClick={() =>
                    setAiIncluded(Object.fromEntries(categories.map((c) => [c.id, false])))
                  }
                >
                  選択解除
                </button>
              </div>

              <button
                type="button"
                className="button btn-fixed-primary"
                disabled={busy || selectedAiCategories.length === 0 || !aiDestRoot.trim()}
                onClick={() => runAiApply(selectedAiCategories)}
              >
                {aiApply.isPending || isAiMoving ? <Spinner size={14} inline /> : null}
                {isAiMoving
                  ? `移動中... (${status.data?.percent ?? 0}%)`
                  : `選択 ${selectedAiCategories.length} フォルダを移動（${selectedAiFileCount.toLocaleString()} 枚）`}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
