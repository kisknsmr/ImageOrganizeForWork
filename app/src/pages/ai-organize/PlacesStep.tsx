import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/client'
import { MiniThumbs } from '../../components/MiniThumbs'
import { QueryState } from '../../components/QueryState'
import { Spinner } from '../../components/Spinner'
import { getApiErrorMessage, useToast } from '../../components/useToast'
import type { AiPlace } from '../../types'
import type { AiOrganizeVM } from './useAiOrganize'

/** 一度に出す場所の数 */
const STEP = 8

function period(place: AiPlace): string {
  const [first, last] = [place.first_day?.slice(0, 7), place.last_day?.slice(0, 7)]
  if (!first || !last) return ''
  return first === last ? first : `${first} 〜 ${last}`
}

/** 場所 1 つぶんの行。名前を付ける・付け直す・消す */
function PlaceRow({ place, disabled }: { place: AiPlace; disabled: boolean }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState(place.name ?? '')
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ['ai-places'] })
    queryClient.invalidateQueries({ queryKey: ['ai-discover'] })
  }
  const save = useMutation({
    mutationFn: () => api.aiSavePlace({ id: place.id, name: draft.trim(), lat: place.lat, lon: place.lon }),
    onSuccess: (res) => {
      toast.success(`「${res.name}」と名前を付けました。下の候補に出ます`, 'よく行く場所')
      refresh()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '場所の名前を保存できませんでした'),
  })
  const forget = useMutation({
    mutationFn: () => api.aiDeletePlace(place.id as number),
    onSuccess: () => {
      toast.info(`「${place.name}」の名前を消しました。写真はそのままです`, 'よく行く場所')
      refresh()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '場所の名前を消せませんでした'),
  })
  const saving = save.isPending || forget.isPending
  const area = place.area ?? '地名が分からない場所'
  const changed = draft.trim() !== '' && draft.trim() !== place.name
  return (
    <li className={`place-row ${place.name ? 'named' : ''}`}>
      <div className="place-about">
        <b>{area}</b>
        <span className="muted">
          {place.days.toLocaleString()} 日 · 写真 {place.count.toLocaleString()} 枚（まだ分けていない{' '}
          {place.unsorted_count.toLocaleString()} 枚）
        </span>
        <span className="muted">{period(place)}</span>
      </div>
      <MiniThumbs
        targets={place.items.map((it) => ({
          id: it.id,
          filename: it.filename,
          path: it.path,
          contextLabel: place.name ?? area,
        }))}
        total={place.count}
        allIds={place.file_ids}
        slots={6}
        groupTitle={`${place.name ?? area}（${place.count.toLocaleString()} 枚）`}
      />
      <form
        className="place-name"
        onSubmit={(e) => {
          e.preventDefault()
          if (changed && !saving && !disabled) save.mutate()
        }}
      >
        <input
          type="text"
          className="input"
          value={draft}
          placeholder="名前（例: 自宅、会社）"
          aria-label={`${area} の名前`}
          disabled={disabled || saving}
          onChange={(e) => setDraft(e.target.value)}
        />
        <button type="submit" className="button secondary" disabled={disabled || saving || !changed}>
          {save.isPending ? <Spinner size={12} inline /> : null}
          {place.name ? '付け直す' : '名前を付ける'}
        </button>
        {place.name && (
          <button
            type="button"
            className="link-button"
            disabled={disabled || saving}
            title="付けた名前だけを消します。写真もフォルダも変わりません"
            onClick={() => forget.mutate()}
          >
            名前を消す
          </button>
        )}
      </form>
    </li>
  )
}

/** よく行く場所の一覧。名前を付けると、そこで撮った写真がフォルダ候補になる */
export function PlacesStep({ vm }: { vm: AiOrganizeVM }) {
  const { includeVideos, embeddedCount, busy, refetchStatus } = vm
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [shown, setShown] = useState(STEP)
  const places = useQuery({
    queryKey: ['ai-places', includeVideos],
    queryFn: () => api.aiPlaces(includeVideos),
    enabled: embeddedCount > 0,
  })
  const readExif = useMutation({
    mutationFn: () => api.crossExifStart(includeVideos),
    onSuccess: (res) => {
      if (!res.started) toast.info(res.message ?? '読み取りは済んでいます', '撮影日時と場所')
      refetchStatus()
    },
    onError: (err) => toast.error(getApiErrorMessage(err), '撮影日時と場所の読み取りを始められませんでした'),
  })
  if (embeddedCount === 0) return null

  const data = places.data
  const all = data?.places ?? []
  const named = all.filter((place) => place.name)
  return (
    <article className="card places-card">
      <div className="places-head">
        <h3>よく行く場所</h3>
        <span className="muted">
          {named.length > 0
            ? `名前を付けた場所: ${named.map((place) => place.name).join('、')}`
            : '「自宅」「会社」などの名前を付けると、そこで撮った写真がまとめて候補になります'}
        </span>
        {(data?.unread_count ?? 0) > 0 && (
          <button
            type="button"
            className="button ghost"
            disabled={busy || readExif.isPending}
            title="写真に記録された撮影日時と位置を読み取ります。写真は変わりません"
            onClick={() => readExif.mutate()}
          >
            日時と場所を読み取る（{data?.unread_count.toLocaleString()} 枚）
          </button>
        )}
        <button
          type="button"
          className="button secondary"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? '閉じる' : `場所を見る${all.length > 0 ? `（${all.length.toLocaleString()} か所）` : ''}`}
        </button>
      </div>

      {open && (
        <>
          <QueryState
            isLoading={places.isPending}
            isError={places.isError}
            error={places.error}
            isEmpty={places.isSuccess && all.length === 0}
            loadingMessage="よく行く場所を探しています..."
            emptyMessage="同じ場所で 3 日以上撮った写真は、まだありません。"
          />
          {data && all.length > 0 && (
            <p className="muted places-note">
              位置のある写真は {data.photo_count.toLocaleString()} 枚中 {data.located_count.toLocaleString()}{' '}
              枚です。ほかに {data.borrowed_count.toLocaleString()}{' '}
              枚は、前後 2 時間に撮った写真の場所を使います。地名はアプリの中で調べ、位置は外へ送りません。
            </p>
          )}
          <ul className="place-list">
            {all.slice(0, shown).map((place) => (
              <PlaceRow
                key={`${place.lat},${place.lon},${place.id ?? ''}`}
                place={place}
                disabled={busy}
              />
            ))}
          </ul>
          {all.length > shown && (
            <button
              type="button"
              className="button secondary show-more"
              onClick={() => setShown((count) => count + STEP)}
            >
              もっと見る（あと {(all.length - shown).toLocaleString()} か所）
            </button>
          )}
        </>
      )}
    </article>
  )
}
