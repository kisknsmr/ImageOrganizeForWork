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

  const [similarity, setSimilarity] = useState(0.42)
  const [minFaces, setMinFaces] = useState(2)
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
    mutationFn: () => api.peopleScanStart(similarity, minFaces, includeVideos),
    onSuccess: (res) => {
      if (res.started) {
        toast.success('顔スキャンを開始しました（完了時に自動グルーピングします）', '人物判定')
        refetchStatus()
      } else {
        toast.info(res.message ?? '顔スキャン対象はありません', '人物判定')
      }
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '顔スキャン開始に失敗しました'),
  })

  const recluster = useMutation({
    mutationFn: () => api.peopleCluster(similarity, minFaces),
    onSuccess: (res) => {
      toast.success(
        `${res.total_faces.toLocaleString()} 顔を ${res.people_count} 人に再グルーピングしました`,
        '人物判定',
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
      toast.success(`「${res.name}」として保存しました（再グルーピング時も保持されます）`, '人物判定')
      queryClient.invalidateQueries({ queryKey: ['people-list'] })
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '名前の保存に失敗しました'),
  })

  const ignoreMutation = useMutation({
    mutationFn: ({ id, ignored }: { id: number; ignored: boolean }) => api.personIgnore(id, ignored),
    onSuccess: (_res, vars) => {
      toast.info(vars.ignored ? '非表示（通行人扱い）にしました' : '表示に戻しました', '人物判定')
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
      toast.success(`${res.merged_faces} 顔を 1 人に統合しました`, '人物統合')
      setSelectedIds({})
      queryClient.invalidateQueries({ queryKey: ['people-list'] })
      queryClient.invalidateQueries({ queryKey: ['people-capabilities'] })
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '統合に失敗しました'),
  })

  const exportMutation = useMutation({
    mutationFn: (payload: {
      dest: string
      mode: PeopleExportMode
      personIds: number[]
      people: Array<{ name: string; file_ids: number[] }>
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
      toast.info('人物フォルダ出力の取り消しを開始しました', 'Undo')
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
      toast.warning('出力先フォルダを指定してください', '人物判定')
      return
    }
    const payload = targets.map((p) => ({
      name: (draftNames[p.id] ?? p.name).trim() || p.name,
      file_ids: p.file_ids,
    }))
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

  const runMergeChecked = () => {
    if (checkedPeople.length < 2) return
    // 名前設定済みがあれば最優先、なければ写真枚数が最多の人物を統合先にする
    const sorted = [...checkedPeople].sort(
      (a, b) => Number(b.is_named) - Number(a.is_named) || b.photo_count - a.photo_count,
    )
    const target = sorted[0]
    const sources = sorted.slice(1)
    const ok = window.confirm(
      `チェックした ${checkedPeople.length} グループを「${target.name}」へ 1 人に統合します。\n` +
        `統合されるグループ: ${sources.map((s) => s.name).join('、')}\nよろしいですか？`,
    )
    if (!ok) return
    mergeMutation.mutate({
      targetId: target.id,
      sourceIds: sources.map((s) => s.id),
    })
  }

  const busy =
    startScan.isPending ||
    recluster.isPending ||
    exportMutation.isPending ||
    undoMutation.isPending ||
    mergeMutation.isPending ||
    jobRunning

  const peopleBatches = (caps.data?.recent_batches ?? []).filter((b) =>
    b.categories.some((c) => c.startsWith(prefix)),
  )

  return {
    status,
    jobRunning,
    jobKindLabel,
    refetchStatus,
    similarity,
    setSimilarity,
    minFaces,
    setMinFaces,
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
    runMergeChecked,
    busy,
    peopleBatches,
  }
}

export type PeopleVM = ReturnType<typeof usePeople>
