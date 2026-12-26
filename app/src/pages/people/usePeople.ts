import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import { useJobStatus } from '../../components/useJobStatus'
import { getApiErrorMessage, useToast } from '../../components/useToast'
import type { PeopleExportMode, PersonSummary } from '../../types'

export function usePeople() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { status, jobRunning, jobKindLabel, refetchStatus } = useJobStatus()

  const [similarity, setSimilarity] = useState<number | null>(null)
  const [minFaces, setMinFaces] = useState(2)
  const [mergeSimilar, setMergeSimilar] = useState(false)
  const [includeIgnored, setIncludeIgnored] = useState(false)
  const [includeVideos, setIncludeVideos] = useState(false)
  const [exportMode, setExportMode] = useState<PeopleExportMode>('hardlink')
  const [destInput, setDestInput] = useState<string | null>(null)
  const [selectedIds, setSelectedIds] = useState<Record<number, boolean>>({})
  const [exportingPersonIds, setExportingPersonIds] = useState<number[]>([])
  const [draftNames, setDraftNames] = useState<Record<number, string>>({})

  const caps = useQuery({
    queryKey: ['people-capabilities', includeVideos],
    queryFn: () => api.peopleCapabilities(includeVideos),
    refetchInterval: jobRunning ? 1500 : 8000,
  })

  const peopleQuery = useQuery({
    queryKey: ['people-list', includeIgnored, includeVideos],
    queryFn: () => api.peopleList(includeIgnored, includeVideos),
    placeholderData: keepPreviousData,
  })

  const mergesQuery = useQuery({ queryKey: ['people-merges'], queryFn: api.peopleMerges })
  const refreshPeople = () => {
    for (const key of ['people-list', 'people-capabilities', 'people-merges']) {
      queryClient.invalidateQueries({ queryKey: [key] })
    }
  }

  // ジョブ終了・一時停止時に人物一覧と統計を再取得
  const isFaceScanning = jobRunning && status.data?.kind === 'face_scan'
  const isPeopleExporting =
    jobRunning && (status.data?.kind === 'people_export' || status.data?.kind === 'people_undo')
  const isPaused = status.data?.paused ?? false
  const wasRunning = useRef(false)
  const wasPaused = useRef(false)
  useEffect(() => {
    const finished = wasRunning.current && !jobRunning
    const pausedNow = jobRunning && !wasPaused.current && isPaused
    if (finished || pausedNow) {
      queryClient.invalidateQueries({ queryKey: ['people-capabilities'] })
      queryClient.invalidateQueries({ queryKey: ['people-list'] })
      queryClient.invalidateQueries({ queryKey: ['stats'] })
      queryClient.invalidateQueries({ queryKey: ['folders'] })
    }
    wasRunning.current = jobRunning
    wasPaused.current = isPaused
  }, [jobRunning, isPaused, queryClient])

  const startScan = useMutation({
    mutationFn: () => api.peopleScanStart(similarity, minFaces, mergeSimilar, includeVideos),
    onSuccess: (res) => {
      if (res.started) {
        toast.success('顔スキャンを開始しました（完了時に自動グルーピングします）', 'AI 人物振り分け')
        refetchStatus()
      } else {
        toast.info(res.message ?? '顔スキャン対象はありません', 'AI 人物振り分け')
      }
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '顔スキャン開始に失敗しました'),
  })

  // 入り切りしたら、続けて顔スキャンを動かす（足りない分だけ読み直し、最後に組み直す）
  const highQualityMutation = useMutation({
    mutationFn: async (enabled: boolean) => {
      await api.peopleHighQuality(enabled)
      return api.peopleScanStart(null, minFaces, mergeSimilar, includeVideos)
    },
    onSuccess: (_res, enabled) => {
      toast.info(enabled ? '高精度モードの準備を始めました' : '高精度モードを切って、組み直します', 'AI 人物振り分け')
      setSimilarity(null)
      setSelectedIds({})
      queryClient.invalidateQueries({ queryKey: ['people-capabilities'] })
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '高精度モードを切り替えられませんでした'),
  })

  const recluster = useMutation({
    mutationFn: () => api.peopleCluster(similarity, minFaces, mergeSimilar),
    onSuccess: (res) => {
      toast.success(
        `${res.total_faces.toLocaleString()} 顔を ${res.people_count} 人に再グルーピングしました`,
        'AI 人物振り分け',
      )
      setSelectedIds({})
      queryClient.invalidateQueries({ queryKey: ['people-capabilities'] })
      queryClient.invalidateQueries({ queryKey: ['people-list'] })
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '再グルーピングに失敗しました'),
  })

  const renameMutation = useMutation({
    mutationFn: ({ id, name }: { id: number; name: string }) => api.personRename(id, name),
    onSuccess: (res) => {
      toast.success(`「${res.name}」として保存しました（再グルーピング時も保持されます）`, 'AI 人物振り分け')
      queryClient.invalidateQueries({ queryKey: ['people-list'] })
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '名前の保存に失敗しました'),
  })

  const ignoreMutation = useMutation({
    mutationFn: ({ id, ignored }: { id: number; ignored: boolean }) => api.personIgnore(id, ignored),
    onSuccess: (_res, vars) => {
      toast.info(vars.ignored ? '非表示（通行人扱い）にしました' : '表示に戻しました', 'AI 人物振り分け')
      setSelectedIds((prev) => ({ ...prev, [vars.id]: false }))
      queryClient.invalidateQueries({ queryKey: ['people-list'] })
      queryClient.invalidateQueries({ queryKey: ['people-capabilities'] })
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '更新に失敗しました'),
  })

  const mergeMutation = useMutation({
    mutationFn: ({ targetId, sourceIds }: { targetId: number; sourceIds: number[] }) =>
      api.peopleMerge(targetId, sourceIds),
    onSuccess: (res) => {
      const moved = res.moved_files > 0 ? `（人物フォルダの ${res.moved_files.toLocaleString()} 件も移しました）` : ''
      toast.success(`${res.merged_faces.toLocaleString()} 顔を 1 人にまとめました${moved}`, '人物統合')
      if (res.failed_files > 0) {
        toast.warning(`人物フォルダの ${res.failed_files} 件は移せませんでした`, '人物統合')
      }
      setSelectedIds({})
      refreshPeople()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '統合に失敗しました'),
  })

  const undoMergeMutation = useMutation({
    mutationFn: (mergeId: number) => api.peopleMergeUndo(mergeId),
    onSuccess: (res) => {
      toast.success('統合を元に戻しました', '人物統合')
      if (res.failed_files > 0) {
        toast.warning(`人物フォルダの ${res.failed_files} 件は、元のフォルダへ返せませんでした`, '人物統合')
      }
      refreshPeople()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '統合を元に戻せませんでした'),
  })

  const exportMutation = useMutation({
    mutationFn: (payload: {
      dest: string
      mode: PeopleExportMode
      personIds: number[]
      people: Array<{ id: number; name: string; file_ids: number[] }>
    }) => api.peopleExportStart(payload.dest, payload.mode, payload.people),
    onSuccess: (res, vars) => {
      setExportingPersonIds(vars.personIds)
      setSelectedIds({})
      toast.info(
        `${vars.people.length} 人（延べ ${res.total.toLocaleString()} 件）の出力を開始しました`,
        '人物フォルダ出力',
      )
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '人物フォルダ出力の開始に失敗しました'),
  })

  const undoMutation = useMutation({
    mutationFn: (batchId: string) => api.peopleUndoExportStart(batchId),
    onSuccess: () => {
      toast.info('人物フォルダ出力の取り消しを開始しました')
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '取り消しを開始できませんでした'),
  })

  const people = useMemo(() => peopleQuery.data?.people ?? [], [peopleQuery.data])
  const scanStats = peopleQuery.data?.scan_stats ?? caps.data?.scan_stats
  const prefix = peopleQuery.data?.ai_people_prefix ?? caps.data?.ai_people_prefix ?? '_AI_人物_'
  const destRoot = destInput ?? peopleQuery.data?.destination_default ?? caps.data?.destination_default ?? ''

  // 既定はすべて未チェック（チェックした人物だけ出力し、それ以外は触らない）
  const checkedPeople = people.filter((p) => selectedIds[p.id] === true)
  const checkedPhotoCount = checkedPeople.reduce((sum, p) => sum + p.photo_count, 0)

  const scannedCount = scanStats?.scanned ?? 0
  const totalCount = scanStats?.total ?? 0
  const pendingCount = scanStats?.pending ?? 0
  const totalFaces = scanStats?.total_faces ?? 0
  const excludedVideos = scanStats?.excluded_videos ?? 0
  const scanPct = totalCount > 0 ? Math.min(100, Math.round((scannedCount / totalCount) * 100)) : 0

  const openInExplorer = (targetPath: string) => {
    const p = targetPath.trim()
    if (!p) return
    api.openFolder(p).catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  const withPrefix = (name: string) => {
    const trimmed = name.trim() || '無題'
    return trimmed.startsWith(prefix) ? trimmed : `${prefix}${trimmed}`
  }

  const runExport = (targets: PersonSummary[]) => {
    const dest = destRoot.trim()
    if (!dest) {
      toast.warning('出力先フォルダを指定してください', 'AI 人物振り分け')
      return
    }
    // 写真が全部フォルダへ移してある人は、出すものが無い
    const payload = targets.filter((p) => p.file_ids.length > 0).map((p) => ({
      id: p.id,
      name: (draftNames[p.id] ?? p.name).trim() || p.name,
      file_ids: p.file_ids,
    }))
    if (payload.length === 0) {
      toast.info('選んだ人の写真は、全部フォルダへ移してあります', 'AI 人物振り分け')
      return
    }
    const totalPhotos = payload.reduce((s, p) => s + p.file_ids.length, 0)
    const modeDesc =
      exportMode === 'hardlink'
        ? 'NTFS ハードリンク作成（追加ディスク容量 0 バイト・シーンフォルダの原本はそのまま残ります）'
        : exportMode === 'copy'
          ? 'コピー（原本はそのまま残ります）'
          : '実ファイルの移動'
    const preview = payload
      .slice(0, 6)
      .map((p) => `  ・${withPrefix(p.name)} (${p.file_ids.length.toLocaleString()} 枚)`)
      .join('\n')
    const more = payload.length > 6 ? `\n  …ほか ${payload.length - 6} 人` : ''
    const ok = window.confirm(
      `チェックした ${payload.length} 人（延べ ${totalPhotos.toLocaleString()} 枚）を出力します（未チェックは触りません）。\n` +
        `方式: ${modeDesc}\n` +
        `出力先: ${dest}\\${prefix}<名前>\\\n\n${preview}${more}\n\n` +
        `※「${prefix}」付きフォルダは次回の走査・AI解析から自動で除外されます。\n実行しますか？`,
    )
    if (!ok) return
    exportMutation.mutate({
      dest,
      mode: exportMode,
      personIds: targets.map((p) => p.id),
      people: payload,
    })
  }

  const busy =
    startScan.isPending ||
    recluster.isPending ||
    highQualityMutation.isPending ||
    exportMutation.isPending ||
    undoMutation.isPending ||
    mergeMutation.isPending ||
    undoMergeMutation.isPending ||
    jobRunning

  const peopleBatches = (caps.data?.recent_batches ?? []).filter((b) =>
    b.categories.some((c) => c.startsWith(prefix)),
  )

  return {
    status,
    jobRunning,
    jobKindLabel,
    refetchStatus,
    similarity: similarity ?? caps.data?.high_quality.recommended_similarity ?? 0.5,
    setSimilarity,
    highQuality: caps.data?.high_quality,
    highQualityMutation,
    minFaces,
    setMinFaces,
    mergeSimilar,
    setMergeSimilar,
    includeIgnored,
    setIncludeIgnored,
    includeVideos,
    setIncludeVideos,
    exportMode,
    setExportMode,
    setDestInput,
    selectedIds,
    setSelectedIds,
    exportingPersonIds,
    draftNames,
    setDraftNames,
    caps,
    peopleQuery,
    isFaceScanning,
    isPeopleExporting,
    isPaused,
    startScan,
    recluster,
    renameMutation,
    ignoreMutation,
    exportMutation,
    undoMutation,
    people,
    prefix,
    destRoot,
    checkedPeople,
    checkedPhotoCount,
    scannedCount,
    totalCount,
    pendingCount,
    totalFaces,
    excludedVideos,
    scanPct,
    openInExplorer,
    runExport,
    mergeMutation,
    undoMergeMutation,
    merges: mergesQuery.data?.merges ?? [],
    refreshPeople,
    busy,
    peopleBatches,
  }
}

export type PeopleVM = ReturnType<typeof usePeople>
