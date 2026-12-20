import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api/client'
import { JobControls } from '../components/JobControls'
import { QueryState } from '../components/QueryState'
import { Spinner } from '../components/Spinner'
import { useJobStatus } from '../components/useJobStatus'
import { getApiErrorMessage, useToast } from '../components/useToast'
import type { AiDiscoveredCategory, OrganizeGroup } from '../types'

const isTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window

async function pickFolderDialog(): Promise<string | null> {
  if (!isTauri) return null
  const { open } = await import('@tauri-apps/plugin-dialog')
  const selected = await open({ directory: true, multiple: false })
  return typeof selected === 'string' ? selected : null
}

type OrganizeTab = 'ai' | 'time'

const SOURCE_BADGE: Record<AiDiscoveredCategory['source'], { label: string; cls: string }> = {
  builtin: { label: '自動発見', cls: 'ai-badge-builtin' },
  custom: { label: 'カスタム', cls: 'ai-badge-custom' },
  cluster: { label: '未知グループ（命名可）', cls: 'ai-badge-cluster' },
}

function formatRange(group: OrganizeGroup): string {
  if (!group.start_time) return '日付不明'
  const start = group.start_time.slice(0, 10)
  const end = group.end_time?.slice(0, 10) ?? start
  return start === end ? start : `${start} 〜 ${end}`
}

function formatDateTime(ts: number): string {
  const d = new Date(ts * 1000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function AiOrganizePage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { status, jobRunning, jobKindLabel, refetchStatus } = useJobStatus()
  const [tab, setTab] = useState<OrganizeTab>('ai')

  // --- Phase 1: AI 自動カテゴリー発見 state ---
  const [minScore, setMinScore] = useState(0.22)
  const [minCategoryCount, setMinCategoryCount] = useState(5)
  const [includeClusters, setIncludeClusters] = useState(true)
  const [onlyUnsorted, setOnlyUnsorted] = useState(false)
  const [aiDestInput, setAiDestInput] = useState<string | null>(null)
  const [aiNames, setAiNames] = useState<Record<string, string>>({})
  const [aiIncluded, setAiIncluded] = useState<Record<string, boolean>>({})
  const [newConceptName, setNewConceptName] = useState('')
  const [newConceptPrompt, setNewConceptPrompt] = useState('')
  const [showAddConcept, setShowAddConcept] = useState(false)

  // --- 既存: 日時イベントまとめ state ---
  const [gapHours, setGapHours] = useState(6)
  const [minGroupSize, setMinGroupSize] = useState(2)
  const [timeDestInput, setTimeDestInput] = useState<string | null>(null)
  const [timeNames, setTimeNames] = useState<Record<string, string>>({})
  const [timeIncluded, setTimeIncluded] = useState<Record<string, boolean>>({})

  const aiCaps = useQuery({
    queryKey: ['ai-capabilities'],
    queryFn: api.aiCapabilities,
    refetchInterval: jobRunning ? 1500 : 8000,
  })

  const embeddedCount = aiCaps.data?.embedding_stats.embedded ?? 0
  const totalFiles = aiCaps.data?.embedding_stats.total ?? 0
  const pendingEmbed = aiCaps.data?.embedding_stats.pending ?? 0
  const embedPct = totalFiles > 0 ? Math.min(100, Math.round((embeddedCount / totalFiles) * 100)) : 0

  const discover = useQuery({
    queryKey: [
      'ai-discover',
      minScore,
      minCategoryCount,
      includeClusters,
      onlyUnsorted,
      embeddedCount,
    ],
    queryFn: () =>
      api.aiDiscoverCategories({
        minScore,
        minCategoryCount,
        includeUnknownClusters: includeClusters,
        onlyUnsorted,
        maxPreviewItems: 10,
      }),
    enabled: tab === 'ai' && (aiCaps.data?.available ?? false) && embeddedCount > 0,
  })

  // ジョブが止まった／進んだときに自動発見を再取得
  const wasRunning = useRef(false)
  useEffect(() => {
    if (wasRunning.current && !jobRunning) {
      queryClient.invalidateQueries({ queryKey: ['ai-capabilities'] })
      queryClient.invalidateQueries({ queryKey: ['ai-discover'] })
    }
    wasRunning.current = jobRunning
  }, [jobRunning, queryClient])

  const startEmbed = useMutation({
    mutationFn: api.aiEmbedStart,
    onSuccess: (res) => {
      if (res.started) {
        toast.success('AI 特徴解析を開始しました', 'AI 自動分類')
        refetchStatus()
      } else {
        toast.info(res.message ?? '解析は不要です', 'AI 自動分類')
      }
    },
    onError: (err) => toast.error(getApiErrorMessage(err), 'AI 特徴解析の開始に失敗しました'),
  })

  const addConcept = useMutation({
    mutationFn: () => api.aiAddConcept(newConceptName.trim(), newConceptPrompt.trim() || undefined),
    onSuccess: (res) => {
      toast.success(`カテゴリー「${res.name}」を追加しました（即座に再分類されます）`, 'AI 自動分類')
      setNewConceptName('')
      setNewConceptPrompt('')
      setShowAddConcept(false)
      queryClient.invalidateQueries({ queryKey: ['ai-discover'] })
    },
    onError: (err) => toast.error(getApiErrorMessage(err), 'カテゴリーの追加に失敗しました'),
  })

  const aiApply = useMutation({
    mutationFn: (payload: { dest: string; categories: Array<{ name: string; file_ids: number[] }> }) =>
      api.aiApplyCategories(payload.dest, payload.categories),
    onSuccess: async (res) => {
      const failed = res.failed_ids?.length ?? 0
      if (failed > 0) {
        toast.warning(`移動: ${res.moved} 件 / 失敗: ${failed} 件`, 'AI 自動分類')
      } else {
        toast.success(
          `${res.moved.toLocaleString()} 件を ${res.folders.length} カテゴリーフォルダへ移動しました（Undo可）`,
          'AI 自動分類',
        )
      }
      setAiIncluded({})
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['ai-capabilities'] }),
        queryClient.invalidateQueries({ queryKey: ['ai-discover'] }),
        queryClient.invalidateQueries({ queryKey: ['stats'] }),
        queryClient.invalidateQueries({ queryKey: ['folders'] }),
      ])
    },
    onError: (err) => toast.error(getApiErrorMessage(err), 'カテゴリー移動に失敗しました'),
  })

  const undoBatch = useMutation({
    mutationFn: (batchId: string) => api.aiUndoMoveBatch(batchId),
    onSuccess: async (res) => {
      toast.success(
        `${res.restored.toLocaleString()} 件を元の場所へ戻しました` +
          (res.removed_dirs > 0 ? `（空フォルダ ${res.removed_dirs} 個削除）` : ''),
        'Undo 完了',
      )
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['ai-capabilities'] }),
        queryClient.invalidateQueries({ queryKey: ['ai-discover'] }),
        queryClient.invalidateQueries({ queryKey: ['stats'] }),
        queryClient.invalidateQueries({ queryKey: ['folders'] }),
      ])
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '元に戻す処理に失敗しました'),
  })

  const categories = useMemo(() => discover.data?.categories ?? [], [discover.data])
  const aiPrefix = discover.data?.ai_folder_prefix ?? '_AI_'
  const withAiPrefix = (name: string) => {
    const trimmed = name.trim() || '無題'
    return trimmed.startsWith(aiPrefix) ? trimmed : `${aiPrefix}${trimmed}`
  }
  // 既定はすべて未チェック：人間が確認してチェックを入れたカテゴリーだけ実行し、それ以外は触らない
  const isAiIncluded = (cat: AiDiscoveredCategory) => aiIncluded[cat.id] ?? false
  const selectedAiCategories = categories.filter(isAiIncluded)
  const selectedAiFileCount = selectedAiCategories.reduce((sum, c) => sum + c.count, 0)
  const aiDestRoot = aiDestInput ?? discover.data?.destination_default ?? ''

  const runAiApply = (targetCategories: AiDiscoveredCategory[]) => {
    const dest = aiDestRoot.trim()
    if (!dest) {
      toast.warning('出力先フォルダを指定してください', 'AI 自動分類')
      return
    }
    const payload = targetCategories.map((c) => ({
      name: (aiNames[c.id] ?? c.name).trim() || c.name,
      file_ids: c.file_ids,
    }))
    const totalMove = payload.reduce((s, c) => s + c.file_ids.length, 0)
    const namesPreview = payload
      .slice(0, 6)
      .map((c) => `  ・${withAiPrefix(c.name)} (${c.file_ids.length.toLocaleString()} 枚)`)
      .join('\n')
    const more = payload.length > 6 ? `\n  …ほか ${payload.length - 6} カテゴリー` : ''
    const ok = window.confirm(
      `チェックした ${payload.length} カテゴリー（計 ${totalMove.toLocaleString()} 枚）のみ移動します（未チェックは触りません）。\n` +
        `移動先: ${dest}\\${aiPrefix}<カテゴリー名>\\\n\n${namesPreview}${more}\n\n` +
        `※「${aiPrefix}」付きフォルダは次回のスキャン・AI解析から自動で除外されます。\n` +
        '（移動後も「直前の移動履歴」からワンクリックで元に戻せます）\n実行しますか？',
    )
    if (!ok) return
    aiApply.mutate({ dest, categories: payload })
  }

  // --- 既存: 日時イベントまとめ queries ---
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: api.settings,
    enabled: tab === 'time',
  })
  const timePreview = useQuery({
    queryKey: ['organize-preview', gapHours, minGroupSize],
    queryFn: () => api.organizePreview(gapHours, minGroupSize, 8),
    enabled: tab === 'time',
  })
  const timeGroups = useMemo(() => timePreview.data?.groups ?? [], [timePreview.data])
  const isTimeIncluded = (g: OrganizeGroup) => timeIncluded[g.id] ?? g.start_time != null
  const timeDestRoot =
    timeDestInput ?? (settings.data?.root_path ? `${settings.data.root_path}\\イベント別` : '')
  const selectedTimeGroups = timeGroups.filter(isTimeIncluded)
  const selectedTimeCount = selectedTimeGroups.reduce((s, g) => s + g.count, 0)

  const timeApply = useMutation({
    mutationFn: () =>
      api.organizeApply(
        timeDestRoot.trim(),
        selectedTimeGroups.map((g) => ({
          name: (timeNames[g.id] ?? g.suggested_name).trim() || g.suggested_name,
          file_ids: g.file_ids,
        })),
      ),
    onSuccess: async (res) => {
      toast.success(`${res.moved} 件を ${res.folders.length} フォルダへ整理しました`, 'イベント整理')
      setTimeNames({})
      setTimeIncluded({})
      await timePreview.refetch()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '整理の適用に失敗しました'),
  })

  const busy = startEmbed.isPending || aiApply.isPending || undoBatch.isPending || jobRunning
  const recentBatches = aiCaps.data?.recent_batches ?? []

  return (
    <section className="page wide ai-page">
      <header className="page-header ai-header-row">
        <div>
          <h2>自動カテゴリー分類（AI）</h2>
          <p className="page-subtitle">
            写真の中身をローカル AI で解析し、ゴルフ・食事・旅行などの多いテーマや未知のまとまりを自動でカテゴリーフォルダ候補化します。
          </p>
        </div>
        <div className="view-mode-group" role="tablist" aria-label="分類方式">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'ai'}
            className={`view-mode-button ${tab === 'ai' ? 'active' : ''}`}
            onClick={() => setTab('ai')}
          >
            AI カテゴリー自動発見
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'time'}
            className={`view-mode-button ${tab === 'time' ? 'active' : ''}`}
            onClick={() => setTab('time')}
          >
            日時イベントまとめ
          </button>
        </div>
      </header>

      {tab === 'ai' ? (
        <>
          {/* Step 1: AI 特徴解析ステータス & GPU 実行コントロール */}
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
                {(aiCaps.data?.embedding_stats.excluded_ai ?? 0) > 0 && (
                  <span className="status-chip" title="「_AI_」フォルダへ分類済みのため次回解析から自動除外">
                    {aiPrefix}分類済 除外 {(aiCaps.data?.embedding_stats.excluded_ai ?? 0).toLocaleString()} 件
                  </span>
                )}
                {pendingEmbed > 0 && !jobRunning && (
                  <span className="muted" style={{ fontSize: 12 }}>
                    未解析 {pendingEmbed.toLocaleString()} 件 · 途中で一時停止しても解析済みの分からすぐ分類できます
                  </span>
                )}
              </div>

              <div className="row">
                {jobRunning && status.data?.kind === 'ai_embed' ? (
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

          {/* Step 2: 自動発見パラメーター & 出力先 & 一括適用バー */}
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
                    {aiApply.isPending ? <Spinner size={14} inline /> : null}
                    チェックした {selectedAiCategories.length} フォルダへ移動（
                    {selectedAiFileCount.toLocaleString()} 枚）
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Step 3: 発見されたカテゴリーフォルダ候補グリッド */}
          {embeddedCount === 0 ? (
            <div className="state-card">
              <div className="triage-empty-body">
                <p className="section-title">まだ AI 特徴解析が実行されていません</p>
                <p className="muted">
                  上の「AI 特徴解析を開始」を押すと、AMD GPU（DirectML）で写真の内容を高速解析し、ゴルフ・食事などの多いカテゴリーを自動で発見します。
                </p>
              </div>
            </div>
          ) : (
            <>
              <QueryState
                isLoading={discover.isPending}
                isError={discover.isError}
                error={discover.error}
                isEmpty={false}
                loadingMessage="カテゴリーフォルダ候補を自動集計中..."
              />

              {!discover.isPending && !discover.isError && categories.length === 0 && (
                <div className="state-card">
                  <p className="state-text">
                    現在のしきい値（{minScore.toFixed(2)}）・最小枚数（{minCategoryCount} 枚）に該当するカテゴリーがありません。しきい値を少し下げるか最小枚数を減らしてみてください。
                  </p>
                </div>
              )}

              {categories.length > 0 && (
                <div className="ai-category-grid">
                  {categories.map((cat) => {
                    const checked = isAiIncluded(cat)
                    const badge = SOURCE_BADGE[cat.source]
                    const displayName = aiNames[cat.id] ?? cat.name
                    return (
                      <article
                        key={cat.id}
                        className={`card ai-cat-card ${checked ? 'selected' : ''}`}
                      >
                        <div className="ai-cat-head">
                          <label className="ai-cat-check">
                            <input
                              type="checkbox"
                              checked={checked}
                              disabled={busy}
                              onChange={(e) =>
                                setAiIncluded((prev) => ({ ...prev, [cat.id]: e.target.checked }))
                              }
                            />
                            <span className={`ai-badge ${badge.cls}`}>{badge.label}</span>
                          </label>
                          <span className="ai-cat-meta">
                            <b>{cat.count.toLocaleString()}</b> 枚 · 信頼度 {cat.avg_score.toFixed(2)}
                          </span>
                        </div>

                        <div className="ai-cat-name-row">
                          <span className="ai-prefix-pill" title="AI 分類フォルダ識別記号（次回走査で自動除外）">
                            {aiPrefix}
                          </span>
                          <input
                            type="text"
                            className="input ai-cat-name-input"
                            value={displayName}
                            disabled={busy}
                            aria-label="作成するフォルダ名"
                            onChange={(e) =>
                              setAiNames((prev) => ({ ...prev, [cat.id]: e.target.value }))
                            }
                          />
                          <button
                            type="button"
                            className="button secondary ai-cat-move-btn"
                            disabled={busy || !aiDestRoot.trim()}
                            title={`このカテゴリーの ${cat.count} 枚だけを「${withAiPrefix(displayName)}」フォルダへ移動`}
                            onClick={() => runAiApply([cat])}
                          >
                            移動
                          </button>
                        </div>

                        <div className="ai-cat-thumbs">
                          {cat.items.map((item) => (
                            <div
                              key={item.id}
                              className="ai-mini-thumb"
                              title={`${item.filename} (score: ${item.score.toFixed(3)})`}
                            >
                              <img
                                src={api.thumbnailUrl(item.id)}
                                alt={item.filename}
                                loading="lazy"
                              />
                              <span className="ai-mini-score">{item.score.toFixed(2)}</span>
                            </div>
                          ))}
                          {cat.count > cat.items.length && (
                            <div className="ai-mini-more">
                              +{(cat.count - cat.items.length).toLocaleString()}
                            </div>
                          )}
                        </div>
                      </article>
                    )
                  })}
                </div>
              )}

              {discover.data && discover.data.unclassified_count > 0 && (
                <article className="card ai-unclassified-card">
                  <div className="card-header">
                    <h3>
                      未分類（しきい値未満・少数テーマ）:{' '}
                      {discover.data.unclassified_count.toLocaleString()} 枚
                    </h3>
                    <span className="muted" style={{ fontSize: 12 }}>
                      しきい値を下げるか、独自カテゴリーを追加するとここから拾い上げられます
                    </span>
                  </div>
                  <div className="ai-cat-thumbs">
                    {discover.data.unclassified_items.map((item) => (
                      <div key={item.id} className="ai-mini-thumb" title={item.filename}>
                        <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                        <span className="ai-mini-score">{item.score.toFixed(2)}</span>
                      </div>
                    ))}
                  </div>
                </article>
              )}
            </>
          )}

          {/* Step 4: 移動履歴＆ワンクリック Undo */}
          {recentBatches.length > 0 && (
            <article className="card">
              <h3>直前のカテゴリー移動履歴（元に戻す）</h3>
              <div className="ai-history-list">
                {recentBatches.map((b) => (
                  <div key={b.batch_id} className="ai-history-row">
                    <div>
                      <strong>{b.categories.join(' / ')}</strong>
                      <span className="muted" style={{ marginLeft: 10, fontSize: 12 }}>
                        {b.count.toLocaleString()} 枚 · {formatDateTime(b.created_at)}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="button ghost"
                      disabled={busy}
                      onClick={() => {
                        if (
                          window.confirm(
                            `移動した ${b.count.toLocaleString()} 枚を元のフォルダへ戻しますか？`,
                          )
                        ) {
                          undoBatch.mutate(b.batch_id)
                        }
                      }}
                    >
                      元に戻す
                    </button>
                  </div>
                ))}
              </div>
            </article>
          )}
        </>
      ) : (
        /* 既存: 日時イベントまとめタブ */
        <>
          <div className="toolbar">
            <div className="toolbar-group">
              <span className="status-chip">
                <span className="status-dot" />
                {timeGroups.length} groups
              </span>
              <label className="muted">
                イベント間隔(時間):
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={168}
                  value={gapHours}
                  onChange={(e) => setGapHours(Math.min(168, Math.max(1, Number(e.target.value) || 1)))}
                  disabled={timeApply.isPending}
                  style={{ width: 72, marginLeft: 8 }}
                />
              </label>
              <label className="muted">
                最小枚数:
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={1000}
                  value={minGroupSize}
                  onChange={(e) =>
                    setMinGroupSize(Math.min(1000, Math.max(1, Number(e.target.value) || 1)))
                  }
                  disabled={timeApply.isPending}
                  style={{ width: 64, marginLeft: 8 }}
                />
              </label>
            </div>
            <div className="toolbar-group">
              <input
                className="input"
                type="text"
                value={timeDestRoot}
                onChange={(e) => setTimeDestInput(e.target.value)}
                placeholder="整理先フォルダの絶対パス"
                disabled={timeApply.isPending}
              />
              <button
                className="button"
                type="button"
                disabled={timeApply.isPending || !selectedTimeGroups.length || !timeDestRoot.trim()}
                onClick={() => {
                  if (
                    window.confirm(
                      `${selectedTimeGroups.length} グループ（${selectedTimeCount} 件）を移動しますか？`,
                    )
                  ) {
                    timeApply.mutate()
                  }
                }}
              >
                {timeApply.isPending ? <Spinner size={14} inline /> : null}
                整理を実行 ({selectedTimeGroups.length} / {selectedTimeCount} 件)
              </button>
            </div>
          </div>

          <QueryState
            isLoading={timePreview.isPending}
            isError={timePreview.isError}
            error={timePreview.error}
            isEmpty={!timePreview.isPending && !timePreview.isError && timeGroups.length === 0}
            loadingMessage="イベントグループを作成中..."
            emptyMessage="グループ化できるファイルがありません。"
          />

          {!timePreview.isPending && !timePreview.isError && (
            <div className="list-grid">
              {timeGroups.map((group) => (
                <article key={group.id} className={`card ${isTimeIncluded(group) ? 'selected' : ''}`}>
                  <div className="toolbar-group" style={{ justifyContent: 'space-between', width: '100%' }}>
                    <label className="muted" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <input
                        type="checkbox"
                        checked={isTimeIncluded(group)}
                        onChange={(e) =>
                          setTimeIncluded((prev) => ({ ...prev, [group.id]: e.target.checked }))
                        }
                      />
                      {formatRange(group)}
                    </label>
                    <span className="status-chip">{group.count} 件</span>
                  </div>
                  <input
                    className="input"
                    type="text"
                    value={timeNames[group.id] ?? group.suggested_name}
                    onChange={(e) => setTimeNames((prev) => ({ ...prev, [group.id]: e.target.value }))}
                  />
                  <div className="ai-cat-thumbs">
                    {group.items.map((item) => (
                      <div key={item.id} className="ai-mini-thumb" title={item.filename}>
                        <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                      </div>
                    ))}
                  </div>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  )
}
