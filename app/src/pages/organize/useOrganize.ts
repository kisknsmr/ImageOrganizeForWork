import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../../api/client'
import { usePhotoPreview } from '../../components/photoPreviewStore'
import { useJobStatus } from '../../components/useJobStatus'
import { getApiErrorMessage, useToast } from '../../components/useToast'
import { useTrash } from '../../hooks/useTrash'
import type { BrowseFolders, BulkMoveResult, BulkMoveTarget, Judge, JudgeFilter, JudgeItem } from '../../types'
import { lastSegment } from '../../utils/dayGroups'
import { folderGroups } from '../../utils/folderGroups'
import { buildFolderTree, folderRows, isInside, nextFolder, samePath } from '../../utils/folderTree'
import { refreshPhotoQueries } from '../../utils/photoQueries'

export type OrganizeView = 'list' | 'one'

export const JUDGE_LABEL: Record<Judge, string> = { keep: '残す', discard: '捨てる', skip: 'あとで' }

const FOLDER_KEY = 'photosortx.organize.folder'
const VIEW_KEY = 'photosortx.organize.view'
const OPENED_KEY = 'photosortx.organize.opened'

const withoutMark = (name: string) => name.replace(/^_(MY|AI)_/, '')

function loadOpened(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(OPENED_KEY) ?? '[]')
    return Array.isArray(saved) ? saved.filter((x) => typeof x === 'string') : []
  } catch {
    return []
  }
}

/** フォルダ別に整理: 「一覧」と「1 枚ずつ」で共通の、選んだフォルダ・絞り込み・操作 */
export function useOrganize() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { status, jobRunning, refetchStatus } = useJobStatus()
  const { closePreview } = usePhotoPreview()

  const [savedFolder, setSavedFolder] = useState(() => localStorage.getItem(FOLDER_KEY) ?? '')
  const [view, setViewState] = useState<OrganizeView>(() =>
    localStorage.getItem(VIEW_KEY) === 'one' ? 'one' : 'list',
  )
  const [opened, setOpenedState] = useState(loadOpened)
  const [filter, setFilterState] = useState<JudgeFilter>('none')
  const [searchText, setSearchText] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  /** 「1 枚ずつ」を、この写真から始める */
  const [startId, setStartId] = useState<number | null>(null)
  const [movedHere, setMovedHere] = useState(false)
  /** 直前にまとめて決めた分。次に何かするまで、下の帯から元に戻せる */
  const [lastJudge, setLastJudge] = useState<{ text: string; previous: JudgeItem[] } | null>(null)

  // --- フォルダ ---
  const foldersQuery = useQuery({ queryKey: ['browse-folders'], queryFn: api.browseFolders })
  const tree = useMemo(
    () => buildFolderTree(foldersQuery.data?.folders ?? [], foldersQuery.data?.root_path),
    [foldersQuery.data],
  )
  const root = tree[0] ?? null
  // 覚えていたフォルダが、移したり消したりして無くなっていたら、いちばん上に戻る
  const current = useMemo(
    () => folderRows(tree, () => true).find((row) => samePath(row.node.path, savedFolder))?.node ?? root,
    [tree, savedFolder, root],
  )
  const folder = current?.path ?? ''
  const isRoot = current !== null && current === root
  const folderName = isRoot ? 'すべて' : (current?.label ?? '')
  const upNext = useMemo(() => (current ? nextFolder(tree, current.path) : null), [tree, current])

  const startOver = () => {
    setPage(1)
    setSelectedIds([])
    setStartId(null)
  }
  const setOpened = (paths: string[]) => {
    setOpenedState(paths)
    localStorage.setItem(OPENED_KEY, JSON.stringify(paths))
  }
  const toggleOpened = (path: string) =>
    setOpened(opened.some((p) => samePath(p, path)) ? opened.filter((p) => !samePath(p, path)) : [...opened, path])
  const setFolder = (path: string) => {
    setSavedFolder(path)
    localStorage.setItem(FOLDER_KEY, path)
    // 選んだフォルダが一覧に見えるように、そこまでの道すじを開く
    const onTheWay = folderRows(tree, () => true)
      .map((row) => row.node)
      .filter((node) => node.children.length > 0 && isInside(path, node.path))
      .map((node) => node.path)
    setOpened([...new Set([...opened, ...onTheWay])])
    setSearchText('')
    setSearch('')
    startOver()
  }

  // --- 表示 ---
  const setView = (next: OrganizeView, fromId: number | null = null) => {
    // 右の詳細欄が開いたままだと、写真が狭くなり、矢印キーも取り合いになる
    if (next === 'one') closePreview()
    setViewState(next)
    localStorage.setItem(VIEW_KEY, next)
    setStartId(fromId)
  }
  const setFilter = (next: JudgeFilter) => {
    setFilterState(next)
    startOver()
  }
  useEffect(() => {
    if (searchText === search) return undefined
    // 1 文字打つたびに探しに行かないよう、少し待つ
    const timer = window.setTimeout(() => {
      setSearch(searchText)
      setPage(1)
      setSelectedIds([])
      setStartId(null)
    }, 250)
    return () => window.clearTimeout(timer)
  }, [searchText, search])

  const refresh = useCallback(() => refreshPhotoQueries(queryClient), [queryClient])

  // --- 決める ---
  const undoJudge = useMutation({
    mutationFn: (items: JudgeItem[]) => api.judgeMany(items),
    onSuccess: (res) => {
      toast.success(`${res.updated.toLocaleString()} 枚の判定を元に戻しました`)
      setLastJudge(null)
      refresh()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '元に戻せませんでした'),
  })
  const judgeMany = useMutation({
    mutationFn: ({ ids, action }: { ids: number[]; action: Judge | null }) =>
      api.judgeMany(ids.map((id) => ({ id, action }))),
    onSuccess: (res, { ids, action }) => {
      const count = `${res.updated.toLocaleString()} 枚`
      const done = action ? `${count}を「${JUDGE_LABEL[action]}」に決めました` : `${count}を未判定に戻しました`
      setLastJudge({
        text: action === 'discard' ? `${done}（まだ消していません）` : done,
        previous: res.previous,
      })
      setMovedHere(false)
      const judged = new Set(ids)
      setSelectedIds((prev) => prev.filter((id) => !judged.has(id)))
      refresh()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '判定を保存できませんでした'),
  })
  /** 1 枚決めるたびに数え直すと待たされるので、左の一覧の枚数だけその場で直す */
  const adjustRemaining = (photoPath: string, change: number) =>
    queryClient.setQueryData<BrowseFolders>(['browse-folders'], (data) => {
      const place = photoPath.replace(/[\\/][^\\/]*$/, '')
      return (
        data && {
          ...data,
          folders: data.folders.map((f) =>
            samePath(f.path, place) ? { ...f, remaining: f.remaining + change } : f,
          ),
        }
      )
    })

  const trash = useTrash(() => {
    setSelectedIds([])
    // ゴミ箱へ送った写真の判定は、送った側の「元に戻す」で戻す
    setLastJudge(null)
  })

  // --- 移す ---
  const targetsQuery = useQuery({ queryKey: ['bulk-folders'], queryFn: api.bulkFolders })
  const targetFolders = useMemo(() => targetsQuery.data?.folders ?? [], [targetsQuery.data])
  const targetGroups = useMemo(() => {
    const { ai, mine, other } = folderGroups(targetFolders.filter((f) => !samePath(f.path, folder)))
    return [mine, ai, other]
  }, [targetFolders, folder])
  const mark = targetsQuery.data?.my_folder_prefix ?? '_MY_'
  const isTaken = (name: string) => {
    const path = `${targetsQuery.data?.new_folder_root ?? ''}\\${mark}${withoutMark(name.trim())}`
    return targetFolders.some((f) => samePath(f.path, path))
  }
  const move = useMutation({
    mutationFn: ({ ids, to }: { ids: number[]; to: BulkMoveTarget }) => api.bulkMoveStart(ids, to),
    onSuccess: () => {
      setSelectedIds([])
      setMovedHere(true)
      setLastJudge(null)
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '移せませんでした'),
  })
  const undoMove = useMutation({
    mutationFn: api.aiUndoMoveBatchStart,
    onSuccess: () => refetchStatus(),
    onError: (err) => toast.error(getApiErrorMessage(err), '元に戻せませんでした'),
  })
  const job = status.data
  // この画面で直前に移した分。続けて別の処理をするまで、すぐ戻せるように出しておく
  const lastMove =
    movedHere && job && !job.running && job.kind === 'bulk_move' && job.result
      ? (job.result as unknown as BulkMoveResult)
      : null

  return {
    foldersQuery,
    tree,
    root,
    current,
    folder,
    folderName,
    setFolder,
    upNext,
    opened,
    toggleOpened,
    view,
    setView,
    startId,
    filter,
    setFilter,
    searchText,
    setSearchText,
    search,
    page,
    setPage,
    selectedIds,
    setSelectedIds,
    judgeMany,
    undoJudge,
    lastJudge,
    adjustRemaining,
    refresh,
    trash,
    targetGroups,
    isTaken,
    move,
    moveTo: (ids: number[], path: string) => move.mutate({ ids, to: { destination: path } }),
    /** 自分で作ったフォルダの印を付けて、新しく作る（次の AI 分類で動かされないように） */
    moveToNew: (ids: number[], name: string) =>
      move.mutate({ ids, to: { new_folder: name.trim(), exclude_from_ai: true } }),
    undoMove,
    lastMove,
    lastMoveName: withoutMark(lastSegment(lastMove?.folders[0]?.path ?? '')),
    busy: jobRunning || judgeMany.isPending || undoJudge.isPending || trash.isPending || move.isPending,
  }
}

export type OrganizeVM = ReturnType<typeof useOrganize>
