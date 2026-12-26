import { Spinner } from '../../components/Spinner'
import { isTauri } from '../../utils/env'
import { cleanFolderPath, pickFolderDialog } from '../../utils/folderDialog'
import { DETAIL_CHOICES, STRICTNESS_CHOICES, type Strictness } from './choices'
import type { AiOrganizeVM } from './useAiOrganize'

export function DiscoverStep({ vm }: { vm: AiOrganizeVM }) {
  const {
    status,
    strictness,
    setStrictness,
    photosPerGroup,
    setPhotosPerGroup,
    learnFolders,
    setLearnFolders,
    useContext,
    setUseContext,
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

            <div className="ctrl-grid cols-3">
              <label
                className="ctrl-field"
                title="「確実なものだけ」にすると候補の枚数は減りますが、まちがいも減ります"
              >
                <span className="ctrl-field-label">分類の厳しさ</span>
                <select
                  className="input"
                  value={strictness}
                  onChange={(e) => setStrictness(e.target.value as Strictness)}
                >
                  {STRICTNESS_CHOICES.map((choice) => (
                    <option key={choice.value} value={choice.value}>
                      {choice.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="ctrl-field" title="「新しいまとまり」を、どれくらい細かく分けるかを決めます">
                <span className="ctrl-field-label">まとまりの細かさ</span>
                <select
                  className="input"
                  value={photosPerGroup}
                  disabled={!includeClusters}
                  onChange={(e) => setPhotosPerGroup(Number(e.target.value))}
                >
                  {DETAIL_CHOICES.map((choice) => (
                    <option key={choice.value} value={choice.value}>
                      {choice.label}
                    </option>
                  ))}
                </select>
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
              <label
                className={`ctrl-toggle-chip ${learnFolders ? 'active' : ''}`}
                title="もう分けたフォルダ（_MY_ と _AI_）の写真を見本にして、似た写真をそのフォルダの候補にします"
              >
                <input
                  type="checkbox"
                  checked={learnFolders}
                  onChange={(e) => setLearnFolders(e.target.checked)}
                />
                <span>分けたフォルダを見本にする</span>
              </label>

              <label
                className={`ctrl-toggle-chip ${useContext ? 'active' : ''}`}
                title="同じ日・同じ場所で撮った写真を、同じまとまりに入りやすくします。位置は外へ送りません"
              >
                <input
                  type="checkbox"
                  checked={useContext}
                  onChange={(e) => setUseContext(e.target.checked)}
                />
                <span>日時と場所でまとめる</span>
              </label>

              <label className={`ctrl-toggle-chip ${includeClusters ? 'active' : ''}`}>
                <input
                  type="checkbox"
                  checked={includeClusters}
                  onChange={(e) => setIncludeClusters(e.target.checked)}
                />
                <span>新しいまとまりも探す</span>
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
                チェックした分だけ移します。新しいフォルダは「{aiPrefix}名前」で、下の場所に作ります
              </span>
            </div>

            <div className="path-action-row">
              <input
                id="ai-dest-root"
                type="text"
                className="input"
                value={aiDestRoot}
                onChange={(e) => setAiDestInput(cleanFolderPath(e.target.value))}
                placeholder="対象フォルダの中の「カテゴリー別」"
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
