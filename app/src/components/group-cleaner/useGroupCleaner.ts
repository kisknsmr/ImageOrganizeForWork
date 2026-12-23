import { useMutation, useQueryClient, type QueryKey } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../../api/client'
import type { PhotoGroup } from '../../types'
import { refreshPhotoQueries } from '../../utils/photoQueries'
import { getApiErrorMessage, useToast } from '../useToast'

/** 組を出してからこの時間は「捨てて次へ」を受け付けない。2 度押しで、見ていない組を捨てないため */
const MIN_LOOK_MS = 300

/** 見比べ用の写真の長辺（px）。ぼけ具合が分かる大きさ */
export const PICK_PHOTO_SIZE = 800

/** 次の組の写真を先に読み始めるまでの時間。矢印キーで飛ばしている間は読まない */
const PRELOAD_DELAY_MS = 250
/** 先に読む枚数の上限（ほとんどの組はこれ以下） */
const PRELOAD_MAX = 6

type Discarded = {
  ids: number[]
  /** 捨てる前の組と、一覧での位置。「元に戻す」でそのまま戻す */
  group: PhotoGroup
  index: number
}

function storageKeyFor(name: string): string {
  return `photosortx.cleaner.${name}`
}

/** 前回見ていた組の写真。開き直しても続きから始められる */
function loadAnchor(name: string): number | null {
  try {
    return Number(window.localStorage.getItem(storageKeyFor(name))) || null
  } catch {
    return null
  }
}

/** 組を見失わないための目印にする写真 */
function anchorOf(group: PhotoGroup): number | null {
  return group.best_id ?? group.items[0]?.id ?? null
}

/** 最初に「捨てる」にしておく写真。最後まで比べていない組は、自分で選んでもらう */
function defaultDiscard(group: PhotoGroup): number[] {
  if (group.verified === false || group.best_id == null) return []
  return group.items.filter((item) => item.id !== group.best_id).map((item) => item.id)
}

/** 捨てた写真を組から外す。残す 1 枚も捨てていたら、サーバーと同じ順（くっきり度→サイズ）で選び直す */
function withoutItems(group: PhotoGroup, removed: number[]): PhotoGroup {
  const items = group.items.filter((item) => !removed.includes(item.id))
  const best =
    items.find((item) => item.id === group.best_id) ??
    [...items].sort((a, b) => (b.blur_score ?? 0) - (a.blur_score ?? 0) || b.size - a.size)[0]
  return { ...group, items, count: items.length, best_id: best?.id ?? null }
}

/**
 * 似た写真・同じ写真の組を、1 組ずつ片付ける。
 *
 * 捨てる操作は、サーバーの返事を待たずに次の組へ進む。一覧の作り直しには数秒かかるので、
 * 手元の一覧から片付けた分だけを外し、失敗したときだけ取り直す。
 *
 * @param name 一覧の名前（queryKey の先頭と同じ）
 */
export function useGroupCleaner(name: string, queryKey: QueryKey, groups: PhotoGroup[]) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [anchor, setAnchor] = useState<number | null>(() => loadAnchor(name))
  const [marks, setMarks] = useState<{ groupId: string; ids: number[] } | null>(null)
  const [history, setHistory] = useState<Discarded[]>([])
  const shownAt = useRef(0)

  const index = useMemo(
    () => Math.max(0, groups.findIndex((group) => group.items.some((item) => item.id === anchor))),
    [groups, anchor],
  )
  const current: PhotoGroup | null = groups[index] ?? null
  const discardIds = !current ? [] : marks?.groupId === current.id ? marks.ids : defaultDiscard(current)

  useEffect(() => {
    if (anchor == null) return
    try {
      window.localStorage.setItem(storageKeyFor(name), String(anchor))
    } catch {
      // 保存できなくても動作は続ける
    }
  }, [name, anchor])

  // 次の組の写真を先に読んでおき、進んだ瞬間からくっきり出す
  const next = groups[index + 1]
  useEffect(() => {
    if (!next) return
    const timer = window.setTimeout(() => {
      next.items.slice(0, PRELOAD_MAX).forEach((item) => {
        new Image().src = api.previewUrl(item.id, PICK_PHOTO_SIZE)
      })
    }, PRELOAD_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [next])

  const show = (group: PhotoGroup | undefined) => {
    if (!group) return
    shownAt.current = Date.now()
    setAnchor(anchorOf(group))
    setMarks(null)
  }

  const writeGroups = async (update: (groups: PhotoGroup[]) => PhotoGroup[]) => {
    await queryClient.cancelQueries({ queryKey })
    queryClient.setQueryData<{ groups: PhotoGroup[] }>(
      queryKey,
      (data) => data && { ...data, groups: update(data.groups) },
    )
  }

  const reload = () => void queryClient.invalidateQueries({ queryKey })

  // 捨てる・戻すは押した順に 1 つずつ送る（続けて押しても順番が入れ替わらない）
  const scope = { id: `cleaner-${name}` }

  const trash = useMutation({
    scope,
    mutationFn: (entry: Discarded) => api.batchMoveToTrash(entry.ids),
    onSuccess: (res, entry) => {
      if (res.failed_ids.length > 0) {
        toast.warning(`${res.failed_ids.length} 枚は捨てられませんでした`)
        const ids = entry.ids.filter((id) => !res.failed_ids.includes(id))
        setHistory((prev) =>
          prev.map((e) => (e.group === entry.group ? { ...e, ids } : e)).filter((e) => e.ids.length > 0),
        )
        reload()
      }
      refreshPhotoQueries(queryClient, name)
    },
    onError: (error, entry) => {
      toast.error(getApiErrorMessage(error), '捨てられませんでした')
      setHistory((prev) => prev.filter((e) => e.group !== entry.group))
      reload()
    },
  })

  const restore = useMutation({
    scope,
    mutationFn: (ids: number[]) => api.batchRestore(ids),
    onSuccess: (res) => {
      if (res.failed_ids.length > 0) {
        toast.warning(`${res.failed_ids.length} 枚は元に戻せませんでした。ゴミ箱の画面を確かめてください`)
        reload()
      }
      refreshPhotoQueries(queryClient, name)
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '元に戻せませんでした')
      reload()
    },
  })

  /** 「残す」と「捨てる」を切り替える */
  const toggle = (id: number) => {
    if (!current) return
    setMarks((prev) => {
      const ids = prev?.groupId === current.id ? prev.ids : defaultDiscard(current)
      return { groupId: current.id, ids: ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id] }
    })
  }

  /** 「捨てる」の写真をゴミ箱へ送り、次の組へ進む */
  const discard = () => {
    if (!current || discardIds.length === 0 || Date.now() - shownAt.current < MIN_LOOK_MS) return
    if (
      discardIds.length === current.items.length &&
      !window.confirm('この組の写真は 1 枚も残りません。全部捨てますか？')
    ) {
      return
    }
    const entry: Discarded = { ids: discardIds, group: current, index }
    show(groups[index + 1] ?? groups[index - 1])
    setHistory((prev) => [...prev, entry])
    void writeGroups((list) =>
      list
        .map((group) => (group.id === entry.group.id ? withoutItems(group, entry.ids) : group))
        .filter((group) => group.items.length > 1),
    )
    trash.mutate(entry)
  }

  /** 最後に捨てた組を元に戻し、その組をもう一度出す。続けて押すと、さらに前へ戻る */
  const undo = () => {
    const entry = history.at(-1)
    if (!entry) return
    setHistory((prev) => prev.slice(0, -1))
    void writeGroups((list) => {
      const back = new Set(entry.group.items.map((item) => item.id))
      const rest = list.filter((group) => !group.items.some((item) => back.has(item.id)))
      return [...rest.slice(0, entry.index), entry.group, ...rest.slice(entry.index)]
    })
    show(entry.group)
    setMarks({ groupId: entry.group.id, ids: entry.ids })
    restore.mutate(entry.ids)
  }

  return {
    index,
    current,
    discardIds,
    toggle,
    discard,
    undo,
    lastDiscarded: history.at(-1)?.ids.length ?? 0,
    totalDiscarded: history.reduce((sum, entry) => sum + entry.ids.length, 0),
    show,
    goNext: () => show(groups[index + 1]),
    goPrev: () => show(groups[index - 1]),
    canNext: index < groups.length - 1,
    canPrev: index > 0,
  }
}
