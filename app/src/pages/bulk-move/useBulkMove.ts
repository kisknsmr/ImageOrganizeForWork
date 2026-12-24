import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../api/client'
import { useJobStatus } from '../../components/useJobStatus'
import { getApiErrorMessage, useToast } from '../../components/useToast'
import type { BulkMoveResult, BulkPhoto } from '../../types'
import {
  applyDayPick,
  byAverageScore,
  groupByDay,
  homeCounts,
  keywordFromName,
  lastSegment,
} from '../../utils/dayGroups'
import { folderGroups } from '../../utils/folderGroups'

/** 写真の探し方。すべて / もとのフォルダ名 / 見本に似ている */
export type FindBy = 'all' | 'home' | 'similar'

type Destination = { kind: 'folder'; path: string } | { kind: 'new'; name: string }

/** 一度に出す日の数 */
export const DAY_STEP = 60
const EXCLUDE_KEY = 'photosortx.bulkMove.excludeFromAi'
const NO_PHOTOS: BulkPhoto[] = []
const NO_HOMES: string[] = []
const NOTHING: ReadonlySet<number> = new Set()

const samePath = (a: string, b: string) => a.toLowerCase() === b.toLowerCase()
const withoutMark = (name: string) => name.replace(/^_(MY|AI)_/, '')

export function useBulkMove() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { status, jobRunning, refetchStatus } = useJobStatus()
  const [params, setParams] = useSearchParams()
  const source = params.get('folder') ?? ''

  const [destination, setDestination] = useState<Destination | null>(null)
  const [excludeFromAi, setExcludeState] = useState(() => localStorage.getItem(EXCLUDE_KEY) !== 'false')
  const [selected, setSelected] = useState<ReadonlySet<number>>(NOTHING)
  const [findBy, setFindByState] = useState<FindBy>('all')
  // 「すべて」で絞り込む、もとのフォルダの番号（'' は全部）
  const [homeNo, setHomeNoState] = useState('')
  // もとのフォルダ名から探す言葉。null なら行き先の名前から自動で決める
  const [typedWord, setTypedWord] = useState<string | null>(null)
  const [sampleIds, setSampleIds] = useState<number[]>([])
  const [shownDays, setShownDays] = useState(DAY_STEP)

  // --- フォルダ ---
  const foldersQuery = useQuery({ queryKey: ['bulk-folders'], queryFn: api.bulkFolders })
  const folders = useMemo(() => foldersQuery.data?.folders ?? [], [foldersQuery.data])
  const sourceGroups = useMemo(() => {
    const { ai, mine, other } = folderGroups(folders)
    return [ai, mine, other]
  }, [folders])
  const destinationGroups = useMemo(() => {
    const { ai, mine, other } = folderGroups(folders.filter((f) => !samePath(f.path, source)))
    return [mine, ai, other]
  }, [folders, source])

  const destinationPath = destination?.kind === 'folder' ? destination.path : ''
  const destinationFolder = folders.find((f) => samePath(f.path, destinationPath))
  const destinationName =
    destination?.kind === 'new'
      ? withoutMark(destination.name.trim())
      : destinationPath && withoutMark(lastSegment(destinationPath))
  const mark = foldersQuery.data?.my_folder_prefix ?? '_MY_'
  const pathForNew = (name: string) =>
    `${foldersQuery.data?.new_folder_root ?? ''}\\${excludeFromAi ? mark + withoutMark(name.trim()) : name.trim()}`
  const newFolderPath = destination?.kind === 'new' ? pathForNew(destination.name) : ''
  const isTaken = (name: string) => folders.some((f) => samePath(f.path, pathForNew(name)))
  /** 印の無いフォルダは、次の自動分類でまた動かされることがある */
  const destinationUnmarked =
    destinationFolder?.is_ai_folder === false && !destinationFolder.is_my_folder

  // --- 写真 ---
  const photosQuery = useQuery({
    queryKey: ['bulk-photos', source],
    queryFn: () => api.bulkPhotos(source),
    enabled: source !== '',
  })
  const photos = photosQuery.data?.photos ?? NO_PHOTOS
  const homes = photosQuery.data?.homes ?? NO_HOMES
  const homeOptions = useMemo(() => homeCounts(photos, homes), [photos, homes])

  const homeWord = typedWord ?? keywordFromName(destinationName)
  const wordHomes = useMemo(() => {
    const word = homeWord.trim().toLowerCase()
    return word ? homeOptions.filter((h) => h.path.toLowerCase().includes(word)) : []
  }, [homeOptions, homeWord])
  const wordPhotos = useMemo(() => {
    const hit = new Set(wordHomes.map((h) => h.no))
    return photos.filter((p) => p.home !== null && hit.has(p.home))
  }, [photos, wordHomes])

  const similarQuery = useQuery({
    queryKey: ['bulk-similar', source, destinationPath, sampleIds],
    queryFn: () => api.bulkSimilar(source, sampleIds, destinationPath || null),
    enabled: findBy === 'similar' && source !== '',
  })
  const scores = similarQuery.data?.scores

  const listed = useMemo(() => {
    if (findBy === 'home') return wordPhotos
    if (findBy === 'similar') return scores ? photos.filter((p) => p.id in scores) : NO_PHOTOS
    return homeNo === '' ? photos : photos.filter((p) => p.home === Number(homeNo))
  }, [findBy, homeNo, photos, scores, wordPhotos])

  const days = useMemo(() => {
    const groups = groupByDay(listed)
    const ordered = findBy === 'similar' && scores ? byAverageScore(groups, scores) : groups
    return ordered.map((group) => ({ ...group, ids: group.photos.map((p) => p.id) }))
  }, [findBy, listed, scores])
  /** 絞り込む前の、その日の枚数 */
  const dayTotals = useMemo(() => new Map(groupByDay(photos).map((g) => [g.key, g.photos.length])), [photos])

  // --- 選択 ---
  // 読み直して無くなった写真は、選択からも外れたものとして扱う
  const selectedPhotos = useMemo(() => photos.filter((p) => selected.has(p.id)), [photos, selected])
  const selectedDayCount = useMemo(() => groupByDay(selectedPhotos).length, [selectedPhotos])
  const hiddenCount = useMemo(() => {
    const visible = new Set(listed.map((p) => p.id))
    return selectedPhotos.filter((p) => !visible.has(p.id)).length
  }, [listed, selectedPhotos])

  const dayOrder = useMemo(() => days.map((d) => d.key), [days])
  const pickedDays = useMemo(
    () => days.filter((d) => d.ids.every((id) => selected.has(id))).map((d) => d.key),
    [days, selected],
  )
  const pickDays = (keys: string[]) => setSelected((prev) => applyDayPick(days, prev, keys))
  /** まとまりの中の選択を、渡された写真だけにする */
  const pickPhotos = (groupIds: number[], ids: number[]) =>
    setSelected((prev) => {
      const next = new Set(prev)
      groupIds.forEach((id) => next.delete(id))
      ids.forEach((id) => next.add(id))
      return next
    })

  const setFindBy = (next: FindBy) => {
    // 見本は、押した時点のもので決める。選ぶたびに一覧が変わると、選びにくいため
    if (next === 'similar') {
      setSampleIds([...new Set([...wordPhotos, ...selectedPhotos].map((p) => p.id))])
    }
    setFindByState(next)
    setShownDays(DAY_STEP)
  }
  const setHomeNo = (next: string) => {
    setHomeNoState(next)
    setShownDays(DAY_STEP)
  }
  const setSource = (path: string) => {
    setParams({ folder: path }, { replace: true })
    setSelected(NOTHING)
    setFindByState('all')
    setHomeNo('')
    if (samePath(path, destinationPath)) setDestination(null)
  }
  const setExcludeFromAi = (on: boolean) => {
    setExcludeState(on)
    localStorage.setItem(EXCLUDE_KEY, String(on))
  }

  // --- 移す・戻す ---
  const move = useMutation({
    mutationFn: (to: Destination) =>
      api.bulkMoveStart(
        selectedPhotos.map((p) => p.id),
        to.kind === 'folder'
          ? { destination: to.path }
          : { new_folder: to.name.trim(), exclude_from_ai: excludeFromAi },
      ),
    onSuccess: (res) => {
      setSelected(NOTHING)
      setDestination({ kind: 'folder', path: res.destination })
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '移せませんでした'),
  })

  const history = useQuery({ queryKey: ['move-history'], queryFn: api.aiMoveHistory })
  const undo = useMutation({
    mutationFn: api.aiUndoMoveBatchStart,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['move-history'] })
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '元に戻せませんでした'),
  })

  const job = status.data
  // 直前に移した分。続けて別の処理をするまで、すぐ戻せるように出しておく
  const lastMove =
    job && !job.running && job.kind === 'bulk_move' && job.result
      ? (job.result as unknown as BulkMoveResult)
      : null
  // 「どこへ」は移したあとに選び直せるので、実際に移した先の名前を使う
  const lastMoveName = withoutMark(lastMove?.folders[0]?.name ?? '')

  const openInExplorer = (path: string) => {
    api.openFolder(path).catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  return {
    foldersQuery,
    sourceGroups,
    destinationGroups,
    source,
    setSource,
    destination,
    destinationPath,
    destinationName,
    destinationUnmarked,
    setDestination,
    newFolderPath,
    isTaken,
    mark,
    excludeFromAi,
    setExcludeFromAi,
    photosQuery,
    photos,
    homes,
    homeOptions,
    findBy,
    setFindBy,
    homeNo,
    setHomeNo,
    homeWord,
    setHomeWord: setTypedWord,
    wordHomes,
    wordPhotos,
    sampleIds,
    /** 選んだ写真の中に、まだ見本にしていないものがあるか */
    hasNewSamples: selectedPhotos.some((p) => !sampleIds.includes(p.id)),
    similarQuery,
    listed,
    days,
    dayTotals,
    dayOrder,
    pickedDays,
    pickDays,
    pickPhotos,
    shownDays,
    setShownDays,
    selected,
    selectedCount: selectedPhotos.length,
    selectedDayCount,
    hiddenCount,
    clearSelection: () => setSelected(NOTHING),
    move,
    undo,
    lastMove,
    lastMoveName,
    recentBatches: history.data?.batches ?? [],
    openInExplorer,
    busy: jobRunning || move.isPending || undo.isPending,
  }
}

export type BulkMoveVM = ReturnType<typeof useBulkMove>
