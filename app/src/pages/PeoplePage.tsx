import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api/client'
import { JobControls } from '../components/JobControls'
import { QueryState } from '../components/QueryState'
import { Spinner } from '../components/Spinner'
import { useJobStatus } from '../components/useJobStatus'
import { getApiErrorMessage, useToast } from '../components/useToast'
import type { PeopleExportMode, PersonSummary } from '../types'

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

export function PeoplePage() {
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

  return (
    <section className="page wide ai-page">
      <header className="page-header ai-header-row">
        <div>
          <h2>人物判定（顔認識・人別フォルダ）</h2>
          <p className="page-subtitle">
            写真内の顔をローカル AI（YuNet + SFace）で自動グループ化し、チェックした人物だけを NTFS ハードリンク（追加容量 0 バイト）で「{prefix}名前」フォルダへまとめます。
          </p>
        </div>
      </header>

      {/* Step 1: 顔スキャン状況 */}
      <article className="card ai-embed-card">
        <div className="ai-embed-top">
          <div className="ai-embed-info">
            <span className="status-chip">
              <span className="status-dot" />
              OpenCV YuNet + SFace（ローカル無料）
            </span>
            <span className="ai-embed-stat">
              顔スキャン: <b>{scannedCount.toLocaleString()}</b> / {totalCount.toLocaleString()} 件（
              {scanPct}%）
            </span>
            <span className="muted" style={{ fontSize: 12 }}>
              検出 {totalFaces.toLocaleString()} 顔 · {people.length.toLocaleString()} 人グループ
            </span>
            {!includeVideos && excludedVideos > 0 && (
              <span
                className="status-chip"
                title="高速化のため動画は顔スキャンから自動除外しています（必要な場合のみ「動画も含める」をON）"
              >
                動画除外 {excludedVideos.toLocaleString()} 件（写真のみ）
              </span>
            )}
            <label
              className="ai-check-item"
              title="OFF（推奨）にすると動画を開かずに写真だけ高速スキャンします"
            >
              <input
                type="checkbox"
                checked={includeVideos}
                disabled={busy}
                onChange={(e) => setIncludeVideos(e.target.checked)}
              />
              <span>動画も含める</span>
            </label>
          </div>

          <div className="row">
            {jobRunning && (status.data?.kind === 'face_scan' || status.data?.kind === 'people_export') ? (
              <JobControls paused={status.data?.paused ?? false} onChanged={refetchStatus} />
            ) : (
              <button
                type="button"
                className="button"
                disabled={busy || !(caps.data?.available ?? true) || totalCount === 0}
                onClick={() => startScan.mutate()}
              >
                {startScan.isPending ? <Spinner size={14} inline /> : null}
                {scannedCount > 0 && pendingCount > 0
                  ? `残りを顔スキャン (${pendingCount.toLocaleString()} 件)`
                  : pendingCount === 0 && totalCount > 0
                    ? '全件スキャン済（再クラスタリング）'
                    : '顔スキャンを開始'}
              </button>
            )}
          </div>
        </div>

        {jobRunning && (
          <div className="ai-job-bar">
            <div className="ai-job-bar-meta">
              <span>
                {status.data?.paused ? '一時停止中' : jobKindLabel}: {status.data?.message}
              </span>
              <span>
                {status.data?.percent ?? 0}%
                {(status.data?.total ?? 0) > 0
                  ? ` (${status.data?.current?.toLocaleString()} / ${status.data?.total?.toLocaleString()})`
                  : ''}
              </span>
            </div>
            {(status.data?.percent ?? 0) === 0 ? (
              <progress max={100} />
            ) : (
              <progress value={status.data?.percent ?? 0} max={100} />
            )}
          </div>
        )}

        {!jobRunning && totalCount > 0 && (
          <div className="meter" aria-hidden="true">
            <div className="meter-fill" style={{ width: `${scanPct}%` }} />
          </div>
        )}
      </article>

      {/* Step 2: クラスタリング調整 & 出力コントロール */}
      {totalFaces > 0 && (
        <div className="card ai-controls-card">
          <div className="ai-controls-row">
            <label
              className="ai-control-item"
              title="高いほど別人が混ざりにくく、低いほど角度違い・メガネ違いも同一人物にまとまります"
            >
              <span>同一人物の厳しさ</span>
              <input
                type="range"
                min={0.3}
                max={0.6}
                step={0.02}
                value={similarity}
                onChange={(e) => setSimilarity(Number(e.target.value))}
              />
              <b>{similarity.toFixed(2)}</b>
            </label>

            <label className="ai-control-item" title="この回数以上写っている人物だけグループ表示します">
              <span>最小登場数</span>
              <select
                className="input ai-mini-select"
                value={minFaces}
                onChange={(e) => setMinFaces(Number(e.target.value))}
              >
                <option value={1}>1 枚〜（全員表示）</option>
                <option value={2}>2 枚〜（標準）</option>
                <option value={3}>3 枚〜</option>
                <option value={5}>5 枚〜（主要人物のみ）</option>
                <option value={10}>10 枚〜</option>
              </select>
            </label>

            <button
              type="button"
              className="button secondary"
              disabled={busy}
              onClick={() => recluster.mutate()}
            >
              {recluster.isPending ? <Spinner size={14} inline /> : null}
              この条件で再グルーピング
            </button>

            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={includeIgnored}
                onChange={(e) => setIncludeIgnored(e.target.checked)}
              />
              <span>非表示（通行人）も表示</span>
            </label>

            <button
              type="button"
              className="button ghost"
              disabled={busy || checkedPeople.length < 2}
              onClick={runMergeChecked}
              title="同じ人が複数グループに分かれたとき、両方チェックして 1 人に統合します"
            >
              チェックした {checkedPeople.length} 人を統合
            </button>
          </div>

          <div className="ai-dest-row">
            <label className="ai-dest-label" htmlFor="people-dest-root">
              出力先ルート（チェックした人物だけ「{prefix}名前」フォルダへ作成 · 次回走査から自動除外）
            </label>
            <div className="row" style={{ flex: 1 }}>
              <select
                className="input ai-mode-select"
                value={exportMode}
                disabled={busy}
                onChange={(e) => setExportMode(e.target.value as PeopleExportMode)}
                aria-label="出力方式"
              >
                <option value="hardlink">NTFS ハードリンク（推奨・追加容量 0）</option>
                <option value="copy">コピー（原本を残す）</option>
                <option value="move">移動（原本を移動）</option>
              </select>
              <input
                id="people-dest-root"
                type="text"
                className="input"
                value={destRoot}
                onChange={(e) => setDestInput(e.target.value)}
                placeholder="F:\03_Media\00 Album\カテゴリー別"
                disabled={busy}
              />
              {isTauri && (
                <button
                  type="button"
                  className="button ghost"
                  disabled={busy}
                  onClick={async () => {
                    const picked = await pickFolderDialog()
                    if (picked) setDestInput(picked)
                  }}
                >
                  参照...
                </button>
              )}
              <button
                type="button"
                className="button ghost"
                disabled={!destRoot.trim()}
                title="出力先フォルダをエクスプローラーで開く"
                onClick={() => openInExplorer(destRoot)}
              >
                フォルダを開く
              </button>
              <button
                type="button"
                className="button"
                disabled={busy || checkedPeople.length === 0 || !destRoot.trim()}
                onClick={() => runExport(checkedPeople)}
              >
                {exportMutation.isPending || isPeopleExporting ? <Spinner size={14} inline /> : null}
                {isPeopleExporting
                  ? `出力中... (${status.data?.percent ?? 0}%)`
                  : `チェックした ${checkedPeople.length} 人を出力（${checkedPhotoCount.toLocaleString()} 枚）`}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Step 3: 人物カード一覧 */}
      {caps.isPending && !caps.data && !peopleQuery.data ? (
        <QueryState
          isLoading
          isError={false}
          error={null}
          isEmpty={false}
          loadingMessage="顔スキャン状況を確認中..."
        />
      ) : totalFaces === 0 && !isFaceScanning ? (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">まだ顔スキャンが実行されていません</p>
            <p className="muted">
              上の「顔スキャンを開始」を押すと、写真内の顔を検出して人物ごとに自動グループ化します（途中で一時停止しても、スキャン済みの分からすぐ確認できます）。
            </p>
          </div>
        </div>
      ) : isFaceScanning && !isPaused && people.length === 0 ? (
        <div className="state-card">
          <div className="triage-empty-body">
            <p className="section-title">顔スキャンを実行中です...</p>
            <p className="muted">
              スキャンが完了（または一時停止）すると自動で同一人物ごとにグループ化され、ここに人物一覧が表示されます。
            </p>
          </div>
        </div>
      ) : (
        <>
          <QueryState
            isLoading={peopleQuery.isPending && !peopleQuery.data}
            isError={peopleQuery.isError}
            error={peopleQuery.error}
            isEmpty={false}
            loadingMessage="人物グループを読み込み中..."
          />

          {isFaceScanning && !isPaused && people.length > 0 && (
            <div className="ai-live-banner">
              <span className="muted">
                顔スキャン継続中（{scannedCount.toLocaleString()} / {totalCount.toLocaleString()} 件）— チラつき防止のため一覧は固定表示中です
              </span>
            </div>
          )}

          {!peopleQuery.isPending && !peopleQuery.isError && people.length === 0 && (
            <div className="state-card">
              <p className="state-text">
                現在の条件（最小登場数 {minFaces} 枚）に一致する人物グループがありません。最小登場数を下げるか「再グルーピング」を試してください。
              </p>
            </div>
          )}

          {people.length > 0 && (
            <div className="ai-category-grid">
              {people.map((person) => {
                const checked = selectedIds[person.id] === true
                const isExportingThis =
                  (isPeopleExporting || exportMutation.isPending) &&
                  exportingPersonIds.includes(person.id)
                const draft = draftNames[person.id] ?? person.name
                const dirty = draft.trim() !== '' && draft.trim() !== person.name
                return (
                  <article
                    key={person.id}
                    className={`card ai-cat-card person-card ${checked ? 'selected' : ''} ${isExportingThis ? 'moving' : ''} ${person.ignored ? 'person-ignored' : ''}`}
                  >
                    <div className="person-top">
                      <label className="person-avatar-wrap" title="チェックして出力または統合対象にする">
                        <input
                          type="checkbox"
                          className="person-check"
                          checked={checked}
                          disabled={busy}
                          onChange={(e) =>
                            setSelectedIds((prev) => ({ ...prev, [person.id]: e.target.checked }))
                          }
                        />
                        {person.representative_face_id != null ? (
                          <img
                            className="person-avatar"
                            src={api.faceAvatarUrl(person.representative_face_id, 192)}
                            alt={person.name}
                            loading="lazy"
                          />
                        ) : (
                          <span className="person-avatar person-avatar-fallback">?</span>
                        )}
                      </label>

                      <div className="person-info">
                        <div className="person-badges">
                          <span
                            className={`ai-badge ${person.is_named ? 'ai-badge-custom' : 'ai-badge-builtin'}`}
                          >
                            {person.ignored ? '非表示' : person.is_named ? '名前設定済' : '自動グループ'}
                          </span>
                          <span className="ai-cat-meta">
                            <b>{person.photo_count.toLocaleString()}</b> 枚
                          </span>
                        </div>

                        <div className="ai-cat-name-row">
                          <span className="ai-prefix-pill" title="人物フォルダ識別記号">
                            {prefix}
                          </span>
                          <input
                            type="text"
                            className="input ai-cat-name-input"
                            value={draft}
                            disabled={busy}
                            aria-label="人物名"
                            onChange={(e) =>
                              setDraftNames((prev) => ({ ...prev, [person.id]: e.target.value }))
                            }
                            onKeyDown={(e) => {
                              if (e.key === 'Enter' && dirty) {
                                renameMutation.mutate({ id: person.id, name: draft.trim() })
                              }
                            }}
                          />
                          {dirty && (
                            <button
                              type="button"
                              className="button ai-cat-move-btn"
                              disabled={renameMutation.isPending}
                              onClick={() =>
                                renameMutation.mutate({ id: person.id, name: draft.trim() })
                              }
                            >
                              保存
                            </button>
                          )}
                        </div>

                        <div className="person-actions">
                          <button
                            type="button"
                            className="button secondary person-act-btn"
                            disabled={busy || !destRoot.trim()}
                            onClick={() => runExport([person])}
                          >
                            {isExportingThis ? (
                              <>
                                <Spinner size={12} inline /> 出力中
                              </>
                            ) : (
                              'この人だけ出力'
                            )}
                          </button>
                          <button
                            type="button"
                            className="button ghost person-act-btn"
                            disabled={busy}
                            onClick={() =>
                              ignoreMutation.mutate({ id: person.id, ignored: !person.ignored })
                            }
                          >
                            {person.ignored ? '表示に戻す' : '通行人として非表示'}
                          </button>
                        </div>
                      </div>
                    </div>

                    <div className="ai-cat-thumbs">
                      {person.items.map((item) => (
                        <div key={item.id} className="ai-mini-thumb" title={item.filename}>
                          <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                        </div>
                      ))}
                      {person.photo_count > person.items.length && (
                        <div className="ai-mini-more">
                          +{(person.photo_count - person.items.length).toLocaleString()}
                        </div>
                      )}
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </>
      )}

      {/* Step 4: 人物フォルダ出力履歴（Undo） */}
      {peopleBatches.length > 0 && (
        <article className="card">
          <h3>人物フォルダ出力の履歴（元に戻す）</h3>
          <div className="ai-history-list">
            {peopleBatches.map((b) => (
              <div key={b.batch_id} className="ai-history-row">
                <div>
                  <strong>{b.categories.join(' / ')}</strong>
                  <span className="muted" style={{ marginLeft: 10, fontSize: 12 }}>
                    {b.count.toLocaleString()} 件 · {formatDateTime(b.created_at)}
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
                          `この出力（${b.count.toLocaleString()} 件）を取り消しますか？（ハードリンク/コピーの場合は原本には一切触れず、作成したリンクだけ削除します）`,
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
    </section>
  )
}
