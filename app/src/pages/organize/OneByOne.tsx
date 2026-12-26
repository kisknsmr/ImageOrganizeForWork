import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { api } from '../../api/client'
import { QueryState } from '../../components/QueryState'
import { Thumb } from '../../components/Thumb'
import { getApiErrorMessage, useToast } from '../../components/useToast'
import { useDraggableFiles } from '../../hooks/useDraggableFiles'
import type { Judge } from '../../types'
import { formatDate, formatFileSize } from '../../utils/format'
import { FilterBar } from './FilterBar'
import { FolderDone } from './FolderDone'
import { MoveSelect } from './MoveSelect'
import { JUDGE_LABEL, type OrganizeVM } from './useOrganize'

const KEYS: Array<{ action: Judge; cap: string; arrow: string }> = [
  { action: 'discard', cap: 'A', arrow: '←' },
  { action: 'skip', cap: 'S', arrow: '↓' },
  { action: 'keep', cap: 'D', arrow: '→' },
]
/** 判定の印を写真の上に出しておく時間 */
const STAMP_MS = 220

/** 選んだフォルダの写真を、1 枚ずつ大きく見て決める */
export function OneByOne({ vm }: { vm: OrganizeVM }) {
  const { folder, filter, search } = vm
  const [round, setRound] = useState(0)
  // 決めるたびに並びが縮むと、前の写真へ戻れない。始めたときの並びをそのまま使う
  const order = useQuery({
    queryKey: ['browse-order', folder, filter, search, round],
    queryFn: () => api.browsePhotos({ folder, state: filter, search, page: 1, limit: 1 }),
    enabled: folder !== '',
    staleTime: Infinity,
    gcTime: 0,
  })
  return (
    <>
      <FilterBar vm={vm} />
      <QueryState
        isLoading={order.isPending}
        isError={order.isError}
        error={order.error}
        isEmpty={false}
        loadingMessage="写真を読み込み中..."
      />
      {order.data && (
        <Stage
          key={`${folder}|${filter}|${search}|${round}`}
          vm={vm}
          ids={order.data.ids}
          onAgain={() => setRound((n) => n + 1)}
        />
      )}
    </>
  )
}

type Step = { index: number; id: number; path: string; before: Judge | null; after: Judge }

function Stage({ vm, ids, onAgain }: { vm: OrganizeVM; ids: number[]; onAgain: () => void }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [index, setIndex] = useState(() => Math.max(0, vm.startId === null ? 0 : ids.indexOf(vm.startId)))
  const [steps, setSteps] = useState<Step[]>([])
  /** ここで決めた判定。一覧を読み直さなくても、戻ったときに今の判定が分かるように持つ */
  const [judged, setJudged] = useState<ReadonlyMap<number, Judge | null>>(new Map())
  const [stamp, setStamp] = useState<Judge | null>(null)
  const [zoomed, setZoomed] = useState(false)
  const [saving, setSaving] = useState(false)
  const stampTimer = useRef<number | undefined>(undefined)
  const [seenMove, setSeenMove] = useState(vm.move.submittedAt)

  const id = ids[index]
  const finished = index >= ids.length
  // 見ている写真をフォルダへ移したら（ボタンでも、左のフォルダへ引っぱっても）、次の写真へ進む
  if (vm.move.isSuccess && vm.move.submittedAt !== seenMove) {
    setSeenMove(vm.move.submittedAt)
    if (vm.move.variables.ids[0] === id) setIndex(index + 1)
  }
  const info = useQuery({
    queryKey: ['fileInfo', id],
    queryFn: () => api.fileInfo(id),
    enabled: id !== undefined,
  })
  const photo = info.data
  const judge = id === undefined ? null : judged.has(id) ? judged.get(id)! : (photo?.triage_status ?? null)
  const onDragStart = useDraggableFiles(id === undefined ? [] : [id])

  // 次の 3 枚を先に読んでおき、決めた瞬間に出せるようにする
  const upcoming = ids.slice(index + 1, index + 11)
  useQueries({
    queries: upcoming.slice(0, 3).map((next) => ({
      queryKey: ['fileInfo', next],
      queryFn: () => api.fileInfo(next),
    })),
  })
  const preload = upcoming.slice(0, 3).join(',')
  useEffect(() => {
    for (const next of preload.split(',').filter(Boolean)) new Image().src = api.previewUrl(Number(next))
  }, [preload])

  // 決めた枚数は、見終わったときと、この画面を離れるときに数え直す
  const { refresh } = vm
  useEffect(() => {
    if (finished) refresh()
  }, [finished, refresh])
  useEffect(() => () => refresh(), [refresh])
  useEffect(() => () => window.clearTimeout(stampTimer.current), [])

  const doneCounts = useQuery({
    queryKey: ['browse-photos', vm.folder, 'all', vm.search, 1, 1],
    queryFn: () => api.browsePhotos({ folder: vm.folder, state: 'all', search: vm.search, page: 1, limit: 1 }),
    enabled: finished,
  })

  const show = (next: number) => {
    setZoomed(false)
    setIndex(Math.min(ids.length, Math.max(0, next)))
  }

  const save = async (target: number, action: Judge | null, path: string, before: Judge | null) => {
    setSaving(true)
    try {
      await api.triage(target, action)
      setJudged((prev) => new Map(prev).set(target, action))
      queryClient.setQueryData(['fileInfo', target], (old: typeof photo) => old && { ...old, triage_status: action })
      vm.adjustRemaining(path, Number(action === null) - Number(before === null))
      return true
    } catch (err) {
      toast.error(getApiErrorMessage(err), '判定を保存できませんでした')
      return false
    } finally {
      setSaving(false)
    }
  }

  const decide = async (action: Judge) => {
    if (id === undefined || !photo || saving) return
    setStamp(action)
    window.clearTimeout(stampTimer.current)
    stampTimer.current = window.setTimeout(() => setStamp(null), STAMP_MS)
    if (!(await save(id, action, photo.path, judge))) return
    setSteps((prev) => [...prev, { index, id, path: photo.path, before: judge, after: action }])
    show(index + 1)
  }

  const undo = async () => {
    const last = steps.at(-1)
    if (!last || saving) return
    if (!(await save(last.id, last.before, last.path, last.after))) return
    setSteps((prev) => prev.slice(0, -1))
    show(last.index)
  }

  const onKeyDown = useEffectEvent((e: KeyboardEvent) => {
    const target = e.target as HTMLElement | null
    if (target?.closest('input, textarea, select, .folder-select-panel')) return
    if (e.ctrlKey || e.metaKey) {
      if (e.key.toLowerCase() === 'z') {
        e.preventDefault()
        void undo()
      }
      return
    }
    if (e.altKey || e.repeat) return
    const action = {
      a: 'discard', arrowleft: 'discard', s: 'skip', arrowdown: 'skip', d: 'keep', arrowright: 'keep',
    }[e.key.toLowerCase()] as Judge | undefined
    if (action) {
      e.preventDefault()
      void decide(action)
    } else if (e.code === 'Space' && !target?.closest('button')) {
      e.preventDefault()
      setZoomed(true)
    } else if (e.key === 'PageUp' || e.key === 'PageDown') {
      e.preventDefault()
      show(index + (e.key === 'PageDown' ? 1 : -1))
    }
  })
  const onKeyUp = useEffectEvent((e: KeyboardEvent) => {
    if (e.code === 'Space') setZoomed(false)
  })
  useEffect(() => {
    const down = (e: KeyboardEvent) => onKeyDown(e)
    const up = (e: KeyboardEvent) => onKeyUp(e)
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
    }
  }, [])

  const undoButton = (
    <button
      type="button"
      className="button secondary"
      disabled={saving || steps.length === 0}
      onClick={() => void undo()}
    >
      1つ戻す（Ctrl+Z）
    </button>
  )

  if (finished) {
    return (
      <>
        {doneCounts.data && !doneCounts.isFetching ? (
          <FolderDone vm={vm} counts={doneCounts.data.counts} onAgain={vm.filter === 'none' ? onAgain : undefined} />
        ) : (
          <QueryState isLoading isError={false} error={null} isEmpty={false} loadingMessage="数え直しています..." />
        )}
        {steps.length > 0 && <div className="row">{undoButton}</div>}
      </>
    )
  }

  return (
    <div className="one-by-one">
      <article className="triage-stage">
        <header className="stage-head">
          <div className="stage-head-info">
            <div className="stage-head-fname" title={photo?.filename}>
              {photo?.filename ?? '…'}
            </div>
            <div className="stage-head-path" title={photo?.path}>
              {photo?.path ?? ''}
            </div>
          </div>
          <div className="stage-head-metrics">
            {judge && (
              <span className="status-chip">
                <span className={`status-bead ${judge}`} aria-hidden="true" /> いま「{JUDGE_LABEL[judge]}」
              </span>
            )}
            {photo && (
              <span className="muted stage-head-facts">
                {formatDate(photo.taken_at ?? photo.mtime)} · {formatFileSize(photo.size)}
                {photo.width && photo.height ? ` · ${photo.width}×${photo.height}` : ''}
              </span>
            )}
            <button
              type="button"
              className="icon-button"
              title="前の写真（PageUp）。判定は変わりません"
              aria-label="前の写真"
              disabled={index === 0}
              onClick={() => show(index - 1)}
            >
              ‹
            </button>
            <span className="stage-counter">
              <b>{(index + 1).toLocaleString()}</b> / {ids.length.toLocaleString()}
            </span>
            <button
              type="button"
              className="icon-button"
              title="次の写真（PageDown）。決めずに進みます"
              aria-label="次の写真"
              onClick={() => show(index + 1)}
            >
              ›
            </button>
          </div>
        </header>

        <div className={`light-table ${zoomed ? 'is-zoomed' : ''}`}>
          <div className="photo-frame">
            {photo?.exists === false ? (
              <p className="muted">この写真は、元の場所に見つかりません。</p>
            ) : (
              <img
                key={id}
                className={`triage-image ${zoomed ? 'zoomed' : ''}`}
                src={api.previewUrl(id)}
                alt={photo?.filename ?? ''}
                draggable={!zoomed}
                onDragStart={onDragStart(id)}
                onDoubleClick={() => setZoomed((z) => !z)}
                title="2回続けて押すか、Space を押している間、大きく見えます。左のフォルダへ引っぱると移せます"
              />
            )}
          </div>
          {stamp && <span className={`triage-stamp ${stamp}`}>{JUDGE_LABEL[stamp]}</span>}
        </div>
      </article>

      <div className="keybar" role="group" aria-label="判定">
        {KEYS.map(({ action, cap, arrow }) => (
          <button
            key={action}
            type="button"
            className={`key-pad key-${action} ${stamp === action ? 'hit' : ''}`}
            disabled={saving || !photo}
            onClick={() => void decide(action)}
          >
            <span className="key-cap">{cap}</span>
            <span>{JUDGE_LABEL[action]}</span>
            <small>または {arrow}</small>
          </button>
        ))}
      </div>

      <div className="triage-foot">
        {undoButton}
        <MoveSelect vm={vm} ids={[id]} />
        {vm.lastMove?.batch_id && (
          <button
            type="button"
            className="button ghost undo-move"
            title={`「${vm.lastMoveName}」へ移した写真を、元の場所へ戻します`}
            disabled={vm.busy || vm.undoMove.isPending}
            onClick={() => vm.undoMove.mutate(vm.lastMove!.batch_id!)}
          >
            <span>「{vm.lastMoveName}」への移動を戻す</span>
          </button>
        )}
        {upcoming.length > 0 && (
          <div className="film-frames" aria-label="このあとの写真">
            {upcoming.map((next, i) => (
              <button
                key={next}
                type="button"
                className={`film-frame ${i === 0 ? 'next' : ''}`}
                title={`${i + 1} 枚あとの写真へ進む`}
                onClick={() => show(index + 1 + i)}
              >
                <Thumb id={next} alt="" compact />
                {i === 0 && <span className="next-tag">次</span>}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
