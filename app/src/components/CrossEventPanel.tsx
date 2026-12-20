import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api/client'
import type { CrossCompanionMode, CrossEventSummary, ScanJob } from '../types'
import { JobControls } from './JobControls'
import { QueryState } from './QueryState'
import { Spinner } from './Spinner'
import { getApiErrorMessage, useToast } from './useToast'

type CrossEventPanelProps = {
  jobData?: ScanJob
  jobRunning: boolean
  jobKindLabel: string
  refetchStatus: () => unknown
}

const isTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window

async function pickFolderDialog(): Promise<string | null> {
  if (!isTauri) return null
  const { open } = await import('@tauri-apps/plugin-dialog')
  const selected = await open({ directory: true, multiple: false })
  return typeof selected === 'string' ? selected : null
}

function formatDateTime(ts: number): string {
  const d = new Date(ts * 1000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function formatTimeSpan(startIso: string | null, endIso: string | null): string {
  if (!startIso) return '日時不明'
  const datePart = startIso.slice(0, 10)
  const st = startIso.slice(11, 16)
  const en = endIso ? endIso.slice(11, 16) : st
  return st === en ? `${datePart} ${st}` : `${datePart} ${st}〜${en}`
}

export function CrossEventPanel({
  jobData,
  jobRunning,
  jobKindLabel,
  refetchStatus,
}: CrossEventPanelProps) {
  const toast = useToast()
  const queryClient = useQueryClient()

  const [selectedFolder, setSelectedFolder] = useState<string>('')
  const [gapHours, setGapHours] = useState(4)
  const [windowHours, setWindowHours] = useState(2)
  const [maxDistanceKm, setMaxDistanceKm] = useState(5)
  const [minAnchorCount, setMinAnchorCount] = useState(2)
  const [pullFromAiFolders, setPullFromAiFolders] = useState(true)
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
      pullFromAiFolders,
      includeVideos,
    ],
    queryFn: () =>
      api.crossEventsPreview({
        targetFolder: activeFolder,
        gapHours,
        windowHours,
        maxDistanceKm,
        minAnchorCount,
        pullFromAiFolders,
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
      toast.info('元の状態へ戻す処理を開始しました', 'Undo')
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
  const exifStats = previewQuery.data?.exif_stats ?? foldersQuery.data?.exif_stats
  const uncachedGps = previewQuery.data?.uncached_gps_points ?? []
  const recentBatches = foldersQuery.data?.recent_batches ?? []

  const getEventCompanionIds = (ev: CrossEventSummary): number[] => {
    if ((pullEnabled[ev.id] ?? true) === false) return []
    return ev.companion_file_ids.filter((id) => !excludedCompanions[id])
  }

  const isEventChecked = (ev: CrossEventSummary) => checkedEvents[ev.id] === true
  const selectedEvents = events.filter(isEventChecked)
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
        `\n\n${previewLines}${more}\n\n（実行後も「直前の移動履歴」からワンクリックで Undo できます）\n実行しますか？`,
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

  return (
    <>
      {/* Step 1: 深掘り対象フォルダ選択 ＋ EXIF 撮影日時・GPS キャッシュ状況 */}
      <article className="card ai-embed-card">
        <div className="ai-embed-top">
          <div className="ai-embed-info">
            <span className="status-chip">
              <span className="status-dot" />
              撮影日時 × GPS クロス分類
            </span>
            {exifStats && (
              <span className="ai-embed-stat">
                EXIF キャッシュ: <b>{exifStats.scanned.toLocaleString()}</b> /{' '}
                {exifStats.total.toLocaleString()} 件（{exifPct}% · GPS あり{' '}
                {exifStats.with_gps.toLocaleString()} 件）
              </span>
            )}
          </div>

          <div className="row">
            {isCrossJob ? (
              <JobControls paused={jobData?.paused ?? false} onChanged={refetchStatus} />
            ) : (
              exifStats &&
              exifStats.pending > 0 && (
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={() => startExifScan.mutate()}
                  title="ライブラリ全写真の撮影日時と GPS を高速読み取りすると、他フォルダからの引き寄せ精度が上がります"
                >
                  {startExifScan.isPending ? <Spinner size={14} inline /> : null}
                  全写真の撮影日時・GPS を取得（残り {exifStats.pending.toLocaleString()} 件）
                </button>
              )
            )}
          </div>
        </div>

        {isCrossJob && (
          <div className="ai-job-bar">
            <div className="ai-job-bar-meta">
              <span>
                {jobData?.paused ? '一時停止中' : jobKindLabel}: {jobData?.message}
              </span>
              <span>
                {jobData?.percent ?? 0}%
                {(jobData?.total ?? 0) > 0
                  ? ` (${jobData?.current?.toLocaleString()} / ${jobData?.total?.toLocaleString()})`
                  : ''}
              </span>
            </div>
            {(jobData?.percent ?? 0) === 0 ? (
              <progress max={100} />
            ) : (
              <progress value={jobData?.percent ?? 0} max={100} />
            )}
          </div>
        )}

        {/* 分類済みフォルダのクイック切替チップ */}
        {folders.length > 0 && (
          <div className="cross-folder-chips" role="group" aria-label="分類済みフォルダから選択">
            {folders.map((f) => {
              const active = activeFolder.toLowerCase() === f.path.toLowerCase()
              return (
                <button
                  key={f.path}
                  type="button"
                  className={`fchip ${active ? 'active' : ''}`}
                  disabled={busy}
                  onClick={() => {
                    setSelectedFolder(f.path)
                    setCheckedEvents({})
                  }}
                  title={f.path}
                >
                  {f.name}
                  <span className="muted" style={{ marginLeft: 6, fontSize: 11 }}>
                    {f.file_count.toLocaleString()} 枚
                    {f.sub_event_count > 0 ? ` · 済${f.sub_event_count}` : ''}
                  </span>
                </button>
              )
            })}
          </div>
        )}

        <div className="row" style={{ gap: 8 }}>
          <input
            type="text"
            className="input"
            value={activeFolder}
            disabled={busy}
            placeholder="深掘りする分類フォルダを選択（例: F:\03_Media\00 Album\カテゴリー別\_AI_ゴルフ）"
            onChange={(e) => {
              setSelectedFolder(e.target.value)
              setCheckedEvents({})
            }}
          />
          {isTauri && (
            <button
              type="button"
              className="button ghost"
              disabled={busy}
              onClick={async () => {
                const picked = await pickFolderDialog()
                if (picked) {
                  setSelectedFolder(picked)
                  setCheckedEvents({})
                }
              }}
            >
              参照...
            </button>
          )}
          <button
            type="button"
            className="button ghost"
            disabled={!activeFolder.trim()}
            onClick={() => openInExplorer(activeFolder)}
          >
            フォルダを開く
          </button>
        </div>
      </article>

      {/* Step 2: クロス分類パラメーター & 場所名取得 & 一括実行バー */}
      {activeFolder.trim().length > 0 && (
        <div className="card ai-controls-card">
          <div className="ai-controls-row">
            <label className="ai-control-item" title="この時間以上空くと別の回のイベントとして分けます">
              <span>同イベント間隔</span>
              <select
                className="input ai-mini-select"
                value={gapHours}
                onChange={(e) => setGapHours(Number(e.target.value))}
              >
                <option value={2}>2 時間</option>
                <option value={4}>4 時間（標準）</option>
                <option value={6}>6 時間</option>
                <option value={12}>12 時間</option>
              </select>
            </label>

            <label
              className="ai-control-item"
              title="イベントの開始前・終了後に何時間まで他フォルダの関連写真を引き寄せるか"
            >
              <span>前後引き寄せ幅</span>
              <select
                className="input ai-mini-select"
                value={windowHours}
                onChange={(e) => setWindowHours(Number(e.target.value))}
              >
                <option value={0}>引き寄せなし（本体のみ）</option>
                <option value={1}>前後 ±1 時間</option>
                <option value={2}>前後 ±2 時間（標準）</option>
                <option value={4}>前後 ±4 時間</option>
                <option value={6}>前後 ±6 時間</option>
              </select>
            </label>

            <label
              className="ai-control-item"
              title="両方に GPS がある場合、この距離以内の写真だけを引き寄せます（自宅等の誤混入を防止）"
            >
              <span>GPS 距離上限</span>
              <select
                className="input ai-mini-select"
                value={maxDistanceKm}
                onChange={(e) => setMaxDistanceKm(Number(e.target.value))}
              >
                <option value={2}>2 km 以内</option>
                <option value={5}>5 km 以内（標準）</option>
                <option value={15}>15 km 以内</option>
                <option value={50}>50 km 以内</option>
              </select>
            </label>

            <label className="ai-control-item">
              <span>最小本体枚数</span>
              <select
                className="input ai-mini-select"
                value={minAnchorCount}
                onChange={(e) => setMinAnchorCount(Number(e.target.value))}
              >
                <option value={1}>1 枚〜</option>
                <option value={2}>2 枚〜（標準）</option>
                <option value={3}>3 枚〜</option>
                <option value={5}>5 枚〜</option>
              </select>
            </label>

            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={pullFromAiFolders}
                onChange={(e) => setPullFromAiFolders(e.target.checked)}
              />
              <span>他 _AI_ フォルダ（食事・人物等）からも引き寄せ</span>
            </label>

            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={includeVideos}
                disabled={busy}
                onChange={(e) => setIncludeVideos(e.target.checked)}
              />
              <span>動画も含める</span>
            </label>

            {uncachedGps.length > 0 && (
              <button
                type="button"
                className="button secondary"
                disabled={busy}
                onClick={() => startGeocode.mutate(uncachedGps)}
                title="無料 OpenStreetMap で GPS 座標からゴルフ場名や市町村名を取得します（1度取得するとローカルに永続保存されます）"
              >
                {startGeocode.isPending ? <Spinner size={14} inline /> : null}
                GPS から場所名を自動取得（{uncachedGps.length} 地点）
              </button>
            )}
          </div>

          <div className="ai-dest-row">
            <label className="ai-dest-label">
              作成先: {activeFolder}\&lt;イベント名&gt;\（本体は移動・引き寄せ写真は下の方式で合流）
            </label>
            <div className="row" style={{ flex: 1 }}>
              <select
                className="input ai-mode-select"
                value={companionMode}
                disabled={busy}
                onChange={(e) => setCompanionMode(e.target.value as CrossCompanionMode)}
                aria-label="引き寄せ写真の合流方式"
              >
                <option value="hardlink">引き寄せ: ハードリンク（元フォルダにも残す・容量0）</option>
                <option value="move">引き寄せ: 移動（元フォルダから移す）</option>
                <option value="copy">引き寄せ: コピー（元フォルダにも残す）</option>
              </select>
              <button
                type="button"
                className="button secondary"
                disabled={busy || events.length === 0}
                onClick={() =>
                  setCheckedEvents(Object.fromEntries(events.map((ev) => [ev.id, true])))
                }
              >
                すべて選択
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={busy || events.length === 0}
                onClick={() => setCheckedEvents({})}
              >
                解除
              </button>
              <button
                type="button"
                className="button"
                disabled={busy || selectedEvents.length === 0}
                onClick={() => runApply(selectedEvents)}
              >
                {applyMutation.isPending ? <Spinner size={14} inline /> : null}
                チェックした {selectedEvents.length} イベントをまとめる（本体{' '}
                {selectedAnchorCount.toLocaleString()}
                {selectedCompanionCount > 0
                  ? ` ＋ 引き寄せ ${selectedCompanionCount.toLocaleString()}`
                  : ''}{' '}
                枚）
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Step 3: イベントまとめ候補カード一覧 */}
      {!activeFolder.trim() ? (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">深掘りする分類フォルダを選択してください</p>
            <p className="muted">
              先に「AI カテゴリー自動発見」で `_AI_ゴルフ` などを作成するか、上の「参照...」から既存のフォルダを選ぶと、日付・場所ごとのまとめ案と周辺写真のクロス候補を自動提案します。
            </p>
          </div>
        </div>
      ) : (
        <>
          <QueryState
            isLoading={previewQuery.isPending && !previewQuery.data}
            isError={previewQuery.isError}
            error={previewQuery.error}
            isEmpty={false}
            loadingMessage="撮影日時と GPS からイベントまとめ案を集計中..."
          />

          {previewQuery.data && previewQuery.data.sync_info.relinked > 0 && (
            <div className="ai-live-banner">
              <span className="muted">
                エクスプローラーで変更された {previewQuery.data.sync_info.relinked.toLocaleString()}{' '}
                件のパスを既存インデックスへ自動リリンクしました
              </span>
            </div>
          )}

          {!previewQuery.isPending && !previewQuery.isError && events.length === 0 && (
            <div className="state-card">
              <p className="state-text">
                対象フォルダ直下にイベント化できるまとまりが見つかりませんでした（直下ファイル{' '}
                {previewQuery.data?.anchor_total ?? 0} 枚 / 最小本体枚数 {minAnchorCount} 枚）。
              </p>
            </div>
          )}

          {events.length > 0 && (
            <>
              <div className="ai-live-banner">
                <span className="muted">
                  <b>{events.length}</b> 件のイベント候補を検出（対象本体{' '}
                  {previewQuery.data?.anchor_total.toLocaleString()} 枚
                  {(previewQuery.data?.singletons_count ?? 0) > 0
                    ? ` · 最小枚数未満 ${previewQuery.data?.singletons_count} 枚はそのまま保持`
                    : ''}
                  ）
                </span>
                <span className="muted" style={{ fontSize: 11.5 }}>
                  ※引き寄せ候補のサムネをクリックすると、その 1 枚だけ個別に除外／復帰できます
                </span>
              </div>

              <div className="ai-category-grid">
                {events.map((ev) => {
                  const checked = isEventChecked(ev)
                  const pullOn = pullEnabled[ev.id] ?? true
                  const activeCompIds = getEventCompanionIds(ev)
                  const nameVal = draftNames[ev.id] ?? ev.suggested_name
                  return (
                    <article
                      key={ev.id}
                      className={`card ai-cat-card cross-event-card ${checked ? 'selected' : ''}`}
                    >
                      <div className="ai-cat-head">
                        <label className="ai-cat-check">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={busy}
                            onChange={(e) =>
                              setCheckedEvents((prev) => ({ ...prev, [ev.id]: e.target.checked }))
                            }
                          />
                          <span className="ai-badge ai-badge-builtin">
                            {formatTimeSpan(ev.start_time, ev.end_time)}
                          </span>
                          {ev.place_name ? (
                            <span className="ai-badge ai-badge-custom">{ev.place_name}</span>
                          ) : ev.lat != null ? (
                            <span className="ai-badge ai-badge-cluster">GPS あり</span>
                          ) : null}
                        </label>
                        <span className="ai-cat-meta">
                          本体 <b>{ev.anchor_count}</b>
                          {activeCompIds.length > 0 ? ` ＋ 関連 ${activeCompIds.length}` : ''} 枚
                        </span>
                      </div>

                      <div className="ai-cat-name-row">
                        <input
                          type="text"
                          className="input ai-cat-name-input"
                          value={nameVal}
                          disabled={busy}
                          aria-label="イベントフォルダ名"
                          onChange={(e) =>
                            setDraftNames((prev) => ({ ...prev, [ev.id]: e.target.value }))
                          }
                        />
                        <button
                          type="button"
                          className="button secondary ai-cat-move-btn"
                          disabled={busy}
                          onClick={() => runApply([ev])}
                        >
                          まとめる
                        </button>
                      </div>

                      {/* 本体（アンカー）サムネイル */}
                      <div className="cross-section-label">
                        本体（{previewQuery.data?.theme_name}）: {ev.anchor_count} 枚
                      </div>
                      <div className="ai-cat-thumbs">
                        {ev.anchor_items.map((item) => (
                          <div
                            key={item.id}
                            className="ai-mini-thumb"
                            title={`${item.filename} (${item.taken_at})`}
                          >
                            <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                            {item.taken_at && <span className="ai-mini-score">{item.taken_at}</span>}
                          </div>
                        ))}
                        {ev.anchor_count > ev.anchor_items.length && (
                          <div className="ai-mini-more">
                            +{(ev.anchor_count - ev.anchor_items.length).toLocaleString()}
                          </div>
                        )}
                      </div>

                      {/* 同時間帯・近傍のクロス引き寄せ候補 */}
                      {ev.companion_count > 0 && (
                        <div className={`cross-companion-box ${pullOn ? '' : 'off'}`}>
                          <div className="cross-companion-head">
                            <label className="ai-check-item" style={{ fontSize: 12 }}>
                              <input
                                type="checkbox"
                                checked={pullOn}
                                disabled={busy}
                                onChange={(e) =>
                                  setPullEnabled((prev) => ({ ...prev, [ev.id]: e.target.checked }))
                                }
                              />
                              <span>
                                同時間帯の関連写真も一緒にまとめる（+{activeCompIds.length} 枚）
                              </span>
                            </label>
                            <div className="cross-source-pills">
                              {ev.companion_breakdown.slice(0, 4).map((b) => (
                                <span key={b.source} className="cross-source-pill">
                                  {b.source} {b.count}
                                </span>
                              ))}
                            </div>
                          </div>

                          {pullOn && (
                            <div className="ai-cat-thumbs">
                              {ev.companion_items.map((item) => {
                                const isExcl = excludedCompanions[item.id] === true
                                return (
                                  <button
                                    key={item.id}
                                    type="button"
                                    className={`ai-mini-thumb cross-comp-thumb ${isExcl ? 'excluded' : ''}`}
                                    title={`${item.source} / ${item.filename} (${item.taken_at}) — クリックで除外/復帰`}
                                    onClick={() =>
                                      setExcludedCompanions((prev) => ({
                                        ...prev,
                                        [item.id]: !prev[item.id],
                                      }))
                                    }
                                  >
                                    <img
                                      src={api.thumbnailUrl(item.id)}
                                      alt={item.filename}
                                      loading="lazy"
                                    />
                                    <span className="cross-comp-tag">{item.source}</span>
                                    {isExcl && <span className="cross-comp-excl">除外</span>}
                                  </button>
                                )
                              })}
                              {ev.companion_count > ev.companion_items.length && (
                                <div className="ai-mini-more">
                                  +{(ev.companion_count - ev.companion_items.length).toLocaleString()}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      )}
                    </article>
                  )
                })}
              </div>
            </>
          )}
        </>
      )}

      {/* Step 4: 移動履歴（フォルダを開く / Undo） */}
      {recentBatches.length > 0 && (
        <article className="card">
          <h3>直前の移動履歴（元に戻す）</h3>
          <div className="ai-history-list">
            {recentBatches.map((b) => (
              <div key={b.batch_id} className="ai-history-row">
                <div>
                  <strong>{b.categories.join(' / ')}</strong>
                  <span className="muted" style={{ marginLeft: 10, fontSize: 12 }}>
                    {b.count.toLocaleString()} 枚 · {formatDateTime(b.created_at)}
                  </span>
                </div>
                <div className="row" style={{ gap: 6 }}>
                  {b.destination_dir && (
                    <button
                      type="button"
                      className="button ghost"
                      title={b.destination_dir}
                      onClick={() => openInExplorer(b.destination_dir!)}
                    >
                      フォルダを開く
                    </button>
                  )}
                  <button
                    type="button"
                    className="button ghost"
                    disabled={busy}
                    onClick={() => {
                      if (
                        window.confirm(
                          `この操作（${b.count.toLocaleString()} 件）を元に戻しますか？（ハードリンクはリンクのみ削除・移動分は元の場所へ戻ります）`,
                        )
                      ) {
                        undoMutation.mutate(b.batch_id)
                      }
                    }}
                  >
                    元に戻す
                  </button>
                </div>
              </div>
            ))}
          </div>
        </article>
      )}
    </>
  )
}
