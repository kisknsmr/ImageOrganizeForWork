import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { CrossCompanionMode, CrossEventSummary, CrossPullSource, ScanJob } from '../../types'
import { getApiErrorMessage, useToast } from '../useToast'

export type CrossEventPanelProps = {
  /** 最初に選んでおくフォルダ（ほかの画面から来たとき） */
  initialFolder?: string
  jobData?: ScanJob
  jobRunning: boolean
  jobKindLabel: string
  refetchStatus: () => unknown
}

export function useCrossEvent({ initialFolder = '', jobData, jobRunning, jobKindLabel, refetchStatus }: CrossEventPanelProps) {
  const toast = useToast()
  const queryClient = useQueryClient()

  const [selectedFolder, setSelectedFolder] = useState<string>(initialFolder)
  const [gapHours, setGapHours] = useState(24)
  const [windowHours, setWindowHours] = useState(2)
  const [maxDistanceKm, setMaxDistanceKm] = useState(5)
  const [minAnchorCount, setMinAnchorCount] = useState(2)
  const [pullSource, setPullSource] = useState<CrossPullSource>('all')
  const [hideNoCompanion, setHideNoCompanion] = useState(false)
  const [includeVideos, setIncludeVideos] = useState(false)
  const [companionMode, setCompanionMode] = useState<CrossCompanionMode>('hardlink')

  // イベント単位の選択状態（既定はすべて未チェック）・名前編集・引き寄せ ON/OFF・個別除外
  const [checkedEvents, setCheckedEvents] = useState<Record<string, boolean>>({})
  const [draftNames, setDraftNames] = useState<Record<string, string>>({})
  const [pullEnabled, setPullEnabled] = useState<Record<string, boolean>>({})
  const [excludedCompanions, setExcludedCompanions] = useState<Record<number, boolean>>({})

  const foldersQuery = useQuery({
    queryKey: ['cross-folders', includeVideos],
    queryFn: () => api.crossFolders(includeVideos),
    refetchInterval: jobRunning ? 2000 : 10000,
  })

  const folders = useMemo(() => foldersQuery.data?.folders ?? [], [foldersQuery.data])
  const activeFolder = selectedFolder || folders[0]?.path || ''

  const isCrossJob =
    jobRunning &&
    (jobData?.kind === 'exif_scan' ||
      jobData?.kind === 'geocode' ||
      jobData?.kind === 'cross_move' ||
      jobData?.kind === 'ai_undo')

  const previewQuery = useQuery({
    queryKey: [
      'cross-preview',
      activeFolder,
      gapHours,
      windowHours,
      maxDistanceKm,
      minAnchorCount,
      pullSource,
      includeVideos,
    ],
    queryFn: () =>
      api.crossEventsPreview({
        targetFolder: activeFolder,
        gapHours,
        windowHours,
        maxDistanceKm,
        minAnchorCount,
        pullFromAiFolders: pullSource !== 'unsorted',
        pullSource,
        includeVideos,
        maxPreviewItems: 8,
      }),
    enabled: activeFolder.trim().length > 0 && !isCrossJob,
    placeholderData: keepPreviousData,
  })

  // ジョブ完了時にフォルダ一覧・EXIF 統計・クロス提案を最新化
  const wasRunning = useRef(false)
  useEffect(() => {
    if (wasRunning.current && !jobRunning) {
      queryClient.invalidateQueries({ queryKey: ['cross-folders'] })
      queryClient.invalidateQueries({ queryKey: ['cross-preview'] })
      queryClient.invalidateQueries({ queryKey: ['ai-capabilities'] })
      queryClient.invalidateQueries({ queryKey: ['folders'] })
    }
    wasRunning.current = jobRunning
  }, [jobRunning, queryClient])

  const startExifScan = useMutation({
    mutationFn: () => api.crossExifStart(includeVideos),
    onSuccess: (res) => {
      if (res.started) {
        toast.info('全写真の撮影日時・GPS (EXIF) 取得を開始しました', 'クロス分類')
        refetchStatus()
      } else {
        toast.info(res.message ?? '取得済みです', 'クロス分類')
      }
    },
    onError: (err) => toast.error(getApiErrorMessage(err), 'EXIF 取得の開始に失敗しました'),
  })

  const startGeocode = useMutation({
    mutationFn: (points: Array<[number, number]>) => api.crossGeocodeStart(points),
    onSuccess: (res) => {
      toast.info(
        `GPS から ${res.count} 地点の場所名・施設名を取得開始しました（DB にキャッシュされます）`,
        '場所名取得',
      )
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '場所名取得の開始に失敗しました'),
  })

  const applyMutation = useMutation({
    mutationFn: (payload: {
      targetFolder: string
      mode: CrossCompanionMode
      events: Array<{ name: string; anchor_file_ids: number[]; companion_file_ids: number[] }>
    }) => api.crossEventsApplyStart(payload.targetFolder, payload.mode, payload.events),
    onSuccess: (res, vars) => {
      setCheckedEvents({})
      toast.info(
        `${vars.events.length} イベント（計 ${res.total.toLocaleString()} 件）のまとめを開始しました`,
        'イベントまとめ',
      )
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), 'イベントまとめの開始に失敗しました'),
  })

  const undoMutation = useMutation({
    mutationFn: (batchId: string) => api.aiUndoMoveBatchStart(batchId),
    onSuccess: () => {
      toast.info('元の状態へ戻す処理を開始しました')
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '元に戻せませんでした'),
  })

  const openInExplorer = (targetPath: string) => {
    const p = targetPath.trim()
    if (!p) return
    api.openFolder(p).catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  const events = useMemo(() => previewQuery.data?.events ?? [], [previewQuery.data])
  const visibleEvents = useMemo(
    () => (hideNoCompanion ? events.filter((ev) => ev.companion_count > 0) : events),
    [events, hideNoCompanion],
  )
  const hiddenNoCompanionCount = events.length - visibleEvents.length
  const exifStats = previewQuery.data?.exif_stats ?? foldersQuery.data?.exif_stats
  const uncachedGps = previewQuery.data?.uncached_gps_points ?? []
  const recentBatches = foldersQuery.data?.recent_batches ?? []

  const getEventCompanionIds = (ev: CrossEventSummary): number[] => {
    if ((pullEnabled[ev.id] ?? true) === false) return []
    return ev.companion_file_ids.filter((id) => !excludedCompanions[id])
  }

  const isEventChecked = (ev: CrossEventSummary) => checkedEvents[ev.id] === true
  const selectedEvents = visibleEvents.filter(isEventChecked)
  const selectedAnchorCount = selectedEvents.reduce((s, e) => s + e.anchor_count, 0)
  const selectedCompanionCount = selectedEvents.reduce(
    (s, e) => s + getEventCompanionIds(e).length,
    0,
  )

  const runApply = (targets: CrossEventSummary[]) => {
    if (!activeFolder.trim() || targets.length === 0) return
    const payload = targets.map((ev) => ({
      name: (draftNames[ev.id] ?? ev.suggested_name).trim() || ev.suggested_name,
      anchor_file_ids: ev.anchor_file_ids,
      companion_file_ids: getEventCompanionIds(ev),
    }))
    const totalAnchors = payload.reduce((s, e) => s + e.anchor_file_ids.length, 0)
    const totalComp = payload.reduce((s, e) => s + e.companion_file_ids.length, 0)
    const modeDesc =
      companionMode === 'hardlink'
        ? 'NTFS ハードリンク（元フォルダにも残す・追加容量 0）'
        : companionMode === 'move'
          ? '実ファイルを移動（元フォルダから移す）'
          : 'コピー（元フォルダにも残す）'
    const previewLines = payload
      .slice(0, 6)
      .map(
        (e) =>
          `  ・${e.name}（本体 ${e.anchor_file_ids.length} 枚` +
          (e.companion_file_ids.length > 0 ? ` ＋ 引き寄せ ${e.companion_file_ids.length} 枚` : '') +
          '）',
      )
      .join('\n')
    const more = payload.length > 6 ? `\n  …ほか ${payload.length - 6} イベント` : ''
    const ok = window.confirm(
      `チェックした ${payload.length} イベントのみ作成します（未チェックは触りません）。\n` +
        `作成先: ${activeFolder}\\<イベント名>\\\n` +
        `本体移動: ${totalAnchors.toLocaleString()} 枚` +
        (totalComp > 0 ? ` ／ 引き寄せ: ${totalComp.toLocaleString()} 枚（${modeDesc}）` : '') +
        `\n\n${previewLines}${more}\n\n（あとから「これまでの移動」の「元に戻す」で戻せます）\n実行しますか？`,
    )
    if (!ok) return
    applyMutation.mutate({ targetFolder: activeFolder, mode: companionMode, events: payload })
  }

  const busy =
    startExifScan.isPending ||
    startGeocode.isPending ||
    applyMutation.isPending ||
    undoMutation.isPending ||
    jobRunning

  const exifPct =
    exifStats && exifStats.total > 0
      ? Math.min(100, Math.round((exifStats.scanned / exifStats.total) * 100))
      : 0

  return {
    jobData,
    jobKindLabel,
    refetchStatus,
    setSelectedFolder,
    gapHours,
    setGapHours,
    windowHours,
    setWindowHours,
    maxDistanceKm,
    setMaxDistanceKm,
    minAnchorCount,
    setMinAnchorCount,
    pullSource,
    setPullSource,
    hideNoCompanion,
    setHideNoCompanion,
    includeVideos,
    setIncludeVideos,
    companionMode,
    setCompanionMode,
    setCheckedEvents,
    draftNames,
    setDraftNames,
    pullEnabled,
    setPullEnabled,
    excludedCompanions,
    setExcludedCompanions,
    folders,
    activeFolder,
    isCrossJob,
    previewQuery,
    startExifScan,
    startGeocode,
    applyMutation,
    undoMutation,
    openInExplorer,
    events,
    visibleEvents,
    hiddenNoCompanionCount,
    exifStats,
    uncachedGps,
    recentBatches,
    getEventCompanionIds,
    isEventChecked,
    selectedEvents,
    selectedAnchorCount,
    selectedCompanionCount,
    runApply,
    busy,
    exifPct,
  }
}

export type CrossEventVM = ReturnType<typeof useCrossEvent>
