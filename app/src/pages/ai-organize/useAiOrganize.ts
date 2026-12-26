import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../api/client'
import { useJobStatus, useOnJobFinished } from '../../components/useJobStatus'
import { getApiErrorMessage, useToast } from '../../components/useToast'
import type {
  AiDiscoveredCategory,
  AiMovePlan,
  AiRegroupResponse,
  OrganizeGroup,
  OrganizeUnit,
} from '../../types'
import { lastSegment } from '../../utils/dayGroups'
import { STRICTNESS, type Strictness } from './choices'

export type OrganizeTab = 'ai' | 'cross' | 'time'

export function useAiOrganize() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { status, jobRunning, jobKindLabel, refetchStatus } = useJobStatus()
  // ほかの画面から「イベント深掘り」で来たときは、そのフォルダを選んだ状態で始める
  const [params] = useSearchParams()
  const crossFolder = params.get('cross') ?? ''
  const [tab, setTab] = useState<OrganizeTab>(crossFolder ? 'cross' : 'ai')

  // --- Phase 1: AI 自動カテゴリー発見 state ---
  const [strictness, setStrictness] = useState<Strictness>('normal')
  // 新しいまとまり 1 組の枚数のめやす。小さいほど細かく分かれる
  const [photosPerGroup, setPhotosPerGroup] = useState(30)
  const [learnFolders, setLearnFolders] = useState(true)
  const [useContext, setUseContext] = useState(true)
  const [minCategoryCount, setMinCategoryCount] = useState(5)
  const [includeClusters, setIncludeClusters] = useState(true)
  const [onlyUnsorted, setOnlyUnsorted] = useState(false)
  const [includeVideos, setIncludeVideos] = useState(false)
  const [aiDestInput, setAiDestInput] = useState<string | null>(null)
  const [aiNames, setAiNames] = useState<Record<string, string>>({})
  const [aiIncluded, setAiIncluded] = useState<Record<string, boolean>>({})
  const [movingCatIds, setMovingCatIds] = useState<string[]>([])
  // 候補から外した写真（候補の番号 → 写真の番号）。外した写真は移さない
  const [aiDropped, setAiDropped] = useState<Record<string, number[]>>({})
  const [newConceptName, setNewConceptName] = useState('')
  const [newConceptPrompt, setNewConceptPrompt] = useState('')
  const [showAddConcept, setShowAddConcept] = useState(false)
  // 未分類の写真だけをまとめ直した結果。条件を変えて、もう一度押すまで変えない
  const [regroupOptions, setRegroupOptions] = useState({ photosPerGroup: 30, minSimilarity: 0.8, minCount: 5 })
  const [regroupResult, setRegroupResult] = useState<AiRegroupResponse | null>(null)

  // --- 既存: 日時イベントまとめ state ---
  const [timeUnit, setTimeUnit] = useState<OrganizeUnit>('day')
  const [gapHours, setGapHours] = useState(6)
  // 表示する年（'' はすべて）。選んだ年のイベントだけを、数え・動かす
  const [timeYear, setTimeYear] = useState('')
  const [minGroupSize, setMinGroupSize] = useState(2)
  const [timeDestInput, setTimeDestInput] = useState<string | null>(null)
  const [timeNames, setTimeNames] = useState<Record<string, string>>({})
  const [timeIncluded, setTimeIncluded] = useState<Record<string, boolean>>({})

  const aiCaps = useQuery({
    queryKey: ['ai-capabilities', includeVideos],
    queryFn: () => api.aiCapabilities(includeVideos),
    refetchInterval: jobRunning ? 1500 : 8000,
  })

  const embeddedCount = aiCaps.data?.embedding_stats.embedded ?? 0
  const skippedEmbed = aiCaps.data?.embedding_stats.skipped ?? 0
  const excludedVideos = aiCaps.data?.embedding_stats.excluded_videos ?? 0
  const totalFiles = aiCaps.data?.embedding_stats.total ?? 0
  const pendingEmbed = aiCaps.data?.embedding_stats.pending ?? 0
  const doneEmbed = embeddedCount + skippedEmbed
  const embedPct = totalFiles > 0 ? Math.min(100, Math.round((doneEmbed / totalFiles) * 100)) : 0

  const isAiEmbedding = jobRunning && status.data?.kind === 'ai_embed'
  const isAiMoving =
    jobRunning && (status.data?.kind === 'ai_move' || status.data?.kind === 'ai_undo')
  const isPaused = status.data?.paused ?? false

  const discover = useQuery({
    queryKey: [
      'ai-discover',
      strictness,
      minCategoryCount,
      includeClusters,
      onlyUnsorted,
      includeVideos,
      photosPerGroup,
      learnFolders,
      useContext,
    ],
    queryFn: () =>
      api.aiDiscoverCategories({
        ...STRICTNESS[strictness],
        minCategoryCount,
        includeUnknownClusters: includeClusters,
        onlyUnsorted,
        includeVideos,
        maxPreviewItems: 10,
        photosPerGroup,
        learnFolders,
        useContext,
      }),
    enabled:
      tab === 'ai' &&
      (aiCaps.data?.available ?? false) &&
      embeddedCount > 0 &&
      (!isAiEmbedding || isPaused) &&
      !isAiMoving,
    placeholderData: keepPreviousData,
  })

  // 処理が終わったとき・一時停止したときだけ読み直す（実行中のチラつきを防ぐ）
  const refreshAll = () => {
    for (const key of ['ai-capabilities', 'ai-discover', 'ai-places', 'stats', 'folders']) {
      queryClient.invalidateQueries({ queryKey: [key] })
    }
  }
  useOnJobFinished(status.data, refreshAll)
  const onPaused = useEffectEvent(refreshAll)
  const pausedNow = jobRunning && isPaused
  useEffect(() => {
    if (pausedNow) onPaused()
  }, [pausedNow])

  const startEmbed = useMutation({
    mutationFn: () => api.aiEmbedStart(includeVideos),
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
    mutationFn: (payload: {
      dest: string
      catIds: string[]
      categories: AiMovePlan[]
    }) => api.aiApplyCategoriesStart(payload.dest, payload.categories),
    onSuccess: (res, vars) => {
      setMovingCatIds(vars.catIds)
      setAiIncluded({})
      toast.info(
        `${vars.categories.length} フォルダ（計 ${res.total.toLocaleString()} 件）の移動を開始しました`,
        'フォルダ移動',
      )
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), 'カテゴリー移動の開始に失敗しました'),
  })

  const undoBatch = useMutation({
    mutationFn: (batchId: string) => api.aiUndoMoveBatchStart(batchId),
    onSuccess: () => {
      toast.info('元のフォルダへ戻す処理を開始しました')
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '元に戻す処理の開始に失敗しました'),
  })

  const discovered = useMemo(() => discover.data?.categories ?? [], [discover.data])
  const unclassified = useMemo(() => discover.data?.unclassified_ids ?? [], [discover.data])
  const regroup = useMutation({
    mutationFn: () => api.aiRegroup(unclassified, regroupOptions),
    onSuccess: (res) => {
      setRegroupResult(res)
      // 前のまとめ直しで付けたチェックは、中身が変わるので外す
      setAiIncluded((prev) =>
        Object.fromEntries(Object.entries(prev).filter(([id]) => !id.startsWith('regroup:'))),
      )
    },
    onError: (err) => toast.error(getApiErrorMessage(err), 'まとめ直しに失敗しました'),
  })
  // 移した写真や、上の候補に入った写真は除く。残りの組は、見ていたときのまま動かさない
  const regrouped = useMemo(() => {
    const free = new Set(unclassified)
    return (regroupResult?.categories ?? []).flatMap((cat) => {
      const ids = cat.file_ids.filter((id) => free.has(id))
      if (ids.length === 0) return []
      return [{ ...cat, file_ids: ids, count: ids.length, items: cat.items.filter((it) => free.has(it.id)) }]
    })
  }, [regroupResult, unclassified])
  const leftoverIds = useMemo(() => {
    const used = new Set(regrouped.flatMap((cat) => cat.file_ids))
    return unclassified.filter((id) => !used.has(id))
  }, [regrouped, unclassified])
  const leftoverItems = useMemo(() => {
    const left = new Set(leftoverIds)
    const items = [...(regroupResult?.remaining_items ?? []), ...(discover.data?.unclassified_items ?? [])]
    return items.filter((it, i) => left.has(it.id) && items.findIndex((x) => x.id === it.id) === i)
  }, [regroupResult, discover.data, leftoverIds])
  const categories = useMemo(() => [...discovered, ...regrouped], [discovered, regrouped])
  const aiPrefix = discover.data?.ai_folder_prefix ?? '_AI_'
  const withAiPrefix = (name: string) => {
    const trimmed = name.trim() || '無題'
    return trimmed.startsWith(aiPrefix) ? trimmed : `${aiPrefix}${trimmed}`
  }
  // 既定はすべて未チェック：人間が確認してチェックを入れたカテゴリーだけ実行し、それ以外は触らない
  const isAiIncluded = (cat: AiDiscoveredCategory) => aiIncluded[cat.id] ?? false
  /** 候補のうち、実際に移す写真（外した写真を除く） */
  const keptIds = (cat: AiDiscoveredCategory) => {
    const dropped = new Set(aiDropped[cat.id])
    return dropped.size > 0 ? cat.file_ids.filter((id) => !dropped.has(id)) : cat.file_ids
  }
  const setKeptIds = (cat: AiDiscoveredCategory, ids: number[]) => {
    const kept = new Set(ids)
    setAiDropped((prev) => ({ ...prev, [cat.id]: cat.file_ids.filter((id) => !kept.has(id)) }))
  }
  const selectedAiCategories = categories.filter((cat) => isAiIncluded(cat) && keptIds(cat).length > 0)
  const selectedAiFileCount = selectedAiCategories.reduce((sum, c) => sum + keptIds(c).length, 0)
  const aiDestRoot = aiDestInput ?? discover.data?.destination_default ?? ''

  const runAiApply = (targetCategories: AiDiscoveredCategory[]) => {
    const dest = aiDestRoot.trim()
    if (!dest) {
      toast.warning('出力先フォルダを指定してください', 'AI 自動分類')
      return
    }
    const payload = targetCategories.map((c) => ({
      name: (aiNames[c.id] ?? c.name).trim() || c.name,
      file_ids: keptIds(c),
      folder: c.folder,
    }))
    const totalMove = payload.reduce((s, c) => s + c.file_ids.length, 0)
    const namesPreview = payload
      .slice(0, 6)
      .map((c) => {
        const where = c.folder ? `${lastSegment(c.folder)}（もうあるフォルダ）` : withAiPrefix(c.name)
        return `  ・${where} ${c.file_ids.length.toLocaleString()} 枚`
      })
      .join('\n')
    const more = payload.length > 6 ? `\n  …ほか ${payload.length - 6} カテゴリー` : ''
    const ok = window.confirm(
      `チェックした ${payload.length} カテゴリー（計 ${totalMove.toLocaleString()} 枚）のみ移動します（未チェックは触りません）。\n` +
        `新しく作るフォルダの場所: ${dest}\n\n${namesPreview}${more}\n\n` +
        `※「${aiPrefix}」付きフォルダは次回のスキャン・AI解析から自動で除外されます。\n` +
        '（あとから「これまでの移動」の「元に戻す」で戻せます）\n実行しますか？',
    )
    if (!ok) return
    aiApply.mutate({ dest, catIds: targetCategories.map((c) => c.id), categories: payload })
  }

  // --- 既存: 日時イベントまとめ queries ---
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: api.settings,
    enabled: tab === 'time',
  })
  const timePreview = useQuery({
    queryKey: ['organize-preview', timeUnit, timeUnit === 'gap' ? gapHours : null, minGroupSize],
    queryFn: () => api.organizePreview(timeUnit, gapHours, minGroupSize, 8),
    enabled: tab === 'time',
    placeholderData: keepPreviousData,
  })
  const allTimeGroups = useMemo(() => timePreview.data?.groups ?? [], [timePreview.data])
  const timeYears = useMemo(
    () => [...new Set(allTimeGroups.flatMap((g) => g.start_time?.slice(0, 4) ?? []))],
    [allTimeGroups],
  )
  const timeGroups = useMemo(
    () => (timeYear ? allTimeGroups.filter((g) => g.start_time?.startsWith(timeYear)) : allTimeGroups),
    [allTimeGroups, timeYear],
  )
  // 何もしなければ 1 つも選ばない。選んだイベントだけを動かす
  const isTimeIncluded = (g: OrganizeGroup) => timeIncluded[g.id] === true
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
      toast.success(
        `${res.moved.toLocaleString()} 件を ${res.folders.length.toLocaleString()} フォルダへ整理しました（元に戻せます）`,
        'イベント整理',
      )
      queryClient.invalidateQueries({ queryKey: ['ai-capabilities'] })
      setTimeNames({})
      setTimeIncluded({})
      await timePreview.refetch()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '整理の適用に失敗しました'),
  })

  const openInExplorer = (targetPath: string) => {
    const p = targetPath.trim()
    if (!p) return
    api.openFolder(p).catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  const busy = startEmbed.isPending || aiApply.isPending || undoBatch.isPending || jobRunning
  const recentBatches = aiCaps.data?.recent_batches ?? []

  return {
    status,
    jobRunning,
    jobKindLabel,
    refetchStatus,
    tab,
    setTab,
    crossFolder,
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
    aiNames,
    setAiNames,
    setAiIncluded,
    movingCatIds,
    newConceptName,
    setNewConceptName,
    newConceptPrompt,
    setNewConceptPrompt,
    showAddConcept,
    setShowAddConcept,
    timeUnit,
    setTimeUnit,
    timeYear,
    setTimeYear,
    timeYears,
    gapHours,
    setGapHours,
    minGroupSize,
    setMinGroupSize,
    setTimeDestInput,
    timeNames,
    setTimeNames,
    setTimeIncluded,
    aiCaps,
    embeddedCount,
    skippedEmbed,
    excludedVideos,
    totalFiles,
    pendingEmbed,
    embedPct,
    isAiEmbedding,
    isAiMoving,
    isPaused,
    discover,
    startEmbed,
    addConcept,
    aiApply,
    undoBatch,
    categories,
    discovered,
    unclassified,
    regrouped,
    leftoverIds,
    leftoverItems,
    regroup,
    regroupDone: regroupResult !== null,
    regroupOptions,
    setRegroupOptions,
    aiPrefix,
    withAiPrefix,
    isAiIncluded,
    keptIds,
    setKeptIds,
    selectedAiCategories,
    selectedAiFileCount,
    aiDestRoot,
    runAiApply,
    timePreview,
    timeGroups,
    isTimeIncluded,
    timeDestRoot,
    selectedTimeGroups,
    selectedTimeCount,
    timeApply,
    openInExplorer,
    busy,
    recentBatches,
  }
}

export type AiOrganizeVM = ReturnType<typeof useAiOrganize>
