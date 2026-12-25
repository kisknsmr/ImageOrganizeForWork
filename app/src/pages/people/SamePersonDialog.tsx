import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import { QueryState } from '../../components/QueryState'
import { Thumb } from '../../components/Thumb'
import { getApiErrorMessage, useToast } from '../../components/useToast'
import type { SamePersonPair, SamePersonSide } from '../../types'
import { PeopleDialog } from './PeopleDialog'

type Answer =
  | { kind: 'same'; mergeId: number }
  | { kind: 'different'; faceIds: number[] }
  | { kind: 'skip'; key: string }

const pairKey = (pair: SamePersonPair) => `${pair.a.id}-${pair.b.id}`

/** 「同じ人かも？」の組を 1 つずつ見せて、答えてもらう窓 */
export function SamePersonDialog({ onClose }: { onClose: () => void }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const candidates = useQuery({ queryKey: ['people-same'], queryFn: api.peopleSameCandidates, staleTime: 0 })
  const [skipped, setSkipped] = useState<string[]>([])
  const [answers, setAnswers] = useState<Answer[]>([])
  const [largeId, setLargeId] = useState<number | null>(null)

  const refresh = () => {
    setLargeId(null)
    return queryClient.invalidateQueries({ queryKey: ['people-same'] })
  }
  const answer = useMutation({
    mutationFn: async (next: { same: [number, number] } | { different: [number, number] }): Promise<Answer> => {
      if ('same' in next) {
        const res = await api.peopleMerge(next.same[0], [next.same[1]])
        if (res.failed_files > 0) {
          toast.warning(`人物フォルダの ${res.failed_files} 件は移せませんでした`, '人物統合')
        }
        return { kind: 'same', mergeId: res.merge_id }
      }
      return { kind: 'different', faceIds: (await api.peopleDifferent(next.different)).face_ids }
    },
    onSuccess: (done) => {
      setAnswers((prev) => [...prev, done])
      return refresh()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '答えを保存できませんでした'),
  })
  const undo = useMutation({
    mutationFn: async (last: Answer) => {
      if (last.kind === 'same') await api.peopleMergeUndo(last.mergeId)
      else if (last.kind === 'different') await api.peopleDifferentUndo(last.faceIds)
      else setSkipped((prev) => prev.filter((key) => key !== last.key))
    },
    onSuccess: () => {
      setAnswers((prev) => prev.slice(0, -1))
      return refresh()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '1 つ前に戻せませんでした'),
  })

  const waiting = (candidates.data?.pairs ?? []).filter((pair) => !skipped.includes(pairKey(pair)))
  const pair = waiting[0]
  const busy = answer.isPending || undo.isPending || candidates.isFetching
  const left = Math.max(0, (candidates.data?.total ?? 0) - skipped.length)

  // 名前を付けた人を残す。どちらも名前付きなら、残すほうを選んでもらう
  const bothNamed = pair !== undefined && pair.a.is_named && pair.b.is_named
  const keepA = pair !== undefined && (pair.a.is_named || (!pair.b.is_named && pair.a.photo_count >= pair.b.photo_count))
  const same = (keep: SamePersonSide, drop: SamePersonSide) => answer.mutate({ same: [keep.id, drop.id] })
  const sayDifferent = () => pair && answer.mutate({ different: [pair.a.id, pair.b.id] })
  const skip = () => {
    if (!pair) return
    setLargeId(null)
    setSkipped((prev) => [...prev, pairKey(pair)])
    setAnswers((prev) => [...prev, { kind: 'skip', key: pairKey(pair) }])
  }
  const onKey = (key: string) => {
    if (busy || !pair) return
    if (key === '1' && !bothNamed) same(keepA ? pair.a : pair.b, keepA ? pair.b : pair.a)
    else if (key === '2') sayDifferent()
    else if (key === '3') skip()
  }

  const side = (person: SamePersonSide) => (
    <section className="same-side">
      <header>
        <b>{person.name}</b>
        <span className="muted">{person.photo_count.toLocaleString()} 枚</span>
      </header>
      <div className="same-faces">
        {person.faces.map((face) => (
          <button
            key={face.id}
            type="button"
            className={`same-face ${largeId === face.photo_id ? 'on' : ''}`}
            title="押すと、この顔の写真を下に大きく出します"
            onClick={() => setLargeId((now) => (now === face.photo_id ? null : face.photo_id))}
          >
            <img src={api.faceAvatarUrl(face.id, 192)} alt={`${person.name} の顔`} />
          </button>
        ))}
      </div>
    </section>
  )

  return (
    <PeopleDialog
      title="同じ人かも？"
      onClose={onClose}
      onKey={onKey}
      tools={
        <>
          {pair && <span className="preview-pos">のこり {left.toLocaleString()} 組</span>}
          <button
            type="button"
            className="wb-btn"
            disabled={busy || answers.length === 0}
            onClick={() => undo.mutate(answers[answers.length - 1])}
          >
            1 つ前に戻す
          </button>
        </>
      }
    >
      <QueryState
        isLoading={candidates.isPending}
        isError={candidates.isError}
        error={candidates.error}
        isEmpty={false}
        loadingMessage="似ている人を探しています..."
      />
      {candidates.data && !pair && (
        <p className="state-text">
          {skipped.length > 0
            ? '確かめる組は、これで終わりです。「分からない」にした組は、次に開いたときにもう一度出ます。'
            : '似ている人の組は、もうありません。'}
        </p>
      )}
      {pair && (
        <>
          <div className="same-pair">
            {side(pair.a)}
            {side(pair.b)}
          </div>
          {largeId !== null && (
            <button type="button" className="same-large" title="押すと閉じます" onClick={() => setLargeId(null)}>
              <Thumb id={largeId} alt="顔の元の写真" maxSize={1280} />
            </button>
          )}
          <div className="same-foot">
            {bothNamed ? (
              <>
                <button type="button" className="button" disabled={busy} onClick={() => same(pair.a, pair.b)}>
                  同じ人（「{pair.a.name}」を残す）
                </button>
                <button type="button" className="button" disabled={busy} onClick={() => same(pair.b, pair.a)}>
                  同じ人（「{pair.b.name}」を残す）
                </button>
              </>
            ) : (
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => same(keepA ? pair.a : pair.b, keepA ? pair.b : pair.a)}
              >
                1 同じ人
              </button>
            )}
            <button type="button" className="button secondary" disabled={busy} onClick={sayDifferent}>
              2 別の人
            </button>
            <button type="button" className="button ghost" disabled={busy} onClick={skip}>
              3 分からない
            </button>
            <p className="muted">
              似ている度合い {pair.similarity.toFixed(2)}
              {pair.together > 0 && '・同じ写真に 1 回、一緒に写っています（別の人かもしれません）'}
            </p>
          </div>
        </>
      )}
    </PeopleDialog>
  )
}
