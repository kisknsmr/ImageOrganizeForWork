import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { isTauri } from '../utils/env'
import { cleanFolderPath, pickFolderDialog } from '../utils/folderDialog'
import { Spinner } from './Spinner'
import { getApiErrorMessage, useToast } from './useToast'

type LibraryTargetBarProps = {
  /** タイトル表示（例: 分類対象フォルダ / 顔認識の対象フォルダ） */
  label?: string
  /** 動画も含めてスキャンするか */
  includeVideos?: boolean
  /** バックグラウンドジョブ実行中など操作不可フラグ */
  disabled?: boolean
  /** true の場合、対象フォルダ未設定時だけ案内カードを表示（設定済み時は上部バーに集約） */
  onlyWhenUnset?: boolean
}

/**
 * 対象フォルダ未設定時にその場でフォルダ選択・取り込みできる案内バー。
 * 設定済み時は画面最上部の共通トップバー（対象フォルダバー）に集約し、作業領域を広く保つ。
 */
export function LibraryTargetBar({
  label = '分類対象フォルダ',
  includeVideos = false,
  disabled = false,
  onlyWhenUnset = true,
}: LibraryTargetBarProps) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, staleTime: 5000 })
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings, staleTime: 60_000 })

  const currentRoot = cleanFolderPath(stats.data?.root_path ?? '')
  const [draftInput, setDraftInput] = useState<string | null>(null)
  const rawValue = draftInput ?? currentRoot
  const cleaned = cleanFolderPath(rawValue)

  const [debouncedPath, setDebouncedPath] = useState(cleaned)
  useEffect(() => {
    const delay = cleaned === '' ? 0 : 320
    const timer = window.setTimeout(() => setDebouncedPath(cleaned), delay)
    return () => window.clearTimeout(timer)
  }, [cleaned])

  const isSameAsCurrent =
    Boolean(currentRoot) && cleaned.toLowerCase() === currentRoot.toLowerCase()

  // 別フォルダを入力中、またはライブラリ未設定のときにディスク上の有効性・件数を自動確認
  const shouldCheck = debouncedPath.length > 0 && (!isSameAsCurrent || !currentRoot)
  const check = useQuery({
    queryKey: ['scanCheck', debouncedPath, includeVideos],
    queryFn: () => api.scanCheck(debouncedPath, includeVideos),
    enabled: shouldCheck,
  })
  const checkReady = shouldCheck && debouncedPath === cleaned && !check.isFetching
  const pathInvalid = checkReady && check.data != null && !check.data.valid

  const scanMutation = useMutation({
    mutationFn: () => api.scanStart(cleaned, includeVideos),
    onSuccess: () => {
      setDraftInput(null)
      toast.info(
        isSameAsCurrent
          ? '新規写真の差分取り込みを開始しました（既存の解析結果は保持されます）'
          : `対象フォルダを「${cleaned}」へ設定し、取り込みを開始しました`,
        '対象フォルダ',
      )
      queryClient.invalidateQueries({ queryKey: ['scanStatus'] })
      queryClient.invalidateQueries({ queryKey: ['stats'] })
    },
    onError: (err) => {
      toast.error(getApiErrorMessage(err), '対象フォルダの取り込みを開始できませんでした')
    },
  })

  const handleBrowse = async () => {
    try {
      const picked = await pickFolderDialog(cleaned || currentRoot)
      if (picked) {
        setDraftInput(picked)
        setDebouncedPath(picked)
      }
    } catch (err) {
      toast.error(getApiErrorMessage(err), 'フォルダ選択ダイアログを開けませんでした')
    }
  }

  const handleOpen = () => {
    const target = cleaned || currentRoot
    if (!target) return
    api
      .openFolder(target)
      .catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  const busy = disabled || scanMutation.isPending
  const needsApply = Boolean(cleaned) && !isSameAsCurrent

  if (onlyWhenUnset && currentRoot) return null

  return (
    <article className={`card library-target-card ${!currentRoot ? 'unset' : ''}`}>
      <div className="library-target-head">
        <span className="library-target-label">
          {label}
          {!currentRoot ? (
            <span className="library-target-badge unset">未選択</span>
          ) : needsApply ? (
            <span className="library-target-badge pending">変更あり（未取込）</span>
          ) : (
            <span className="library-target-badge active">
              対象中 · {(stats.data?.total ?? 0).toLocaleString()} 件
            </span>
          )}
        </span>
        {needsApply && currentRoot && (
          <button
            type="button"
            className="button ghost"
            style={{ height: 26, padding: '0 10px', fontSize: 11.5 }}
            disabled={busy}
            onClick={() => setDraftInput(null)}
          >
            元のフォルダに戻す
          </button>
        )}
      </div>

      <div className="path-action-row">
        <input
          type="text"
          className="input"
          value={rawValue}
          disabled={busy}
          aria-label={label}
          placeholder="整理したい写真フォルダを「参照...」で選ぶか、パスを入力（例: F:\03_Media\00 Album\01 Pictures）"
          onChange={(e) => setDraftInput(cleanFolderPath(e.target.value))}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && cleaned && !pathInvalid && !busy) {
              scanMutation.mutate()
            }
          }}
        />
        <div className="path-action-btns">
          {isTauri && (
            <button
              type="button"
              className="button secondary btn-fixed-sm"
              disabled={busy}
              onClick={handleBrowse}
              title="OS のフォルダ選択ダイアログから対象フォルダを選ぶ"
            >
              参照...
            </button>
          )}
          <button
            type="button"
            className="button ghost btn-fixed-sm"
            disabled={!cleaned || pathInvalid}
            onClick={handleOpen}
            title="エクスプローラーで開く"
          >
            開く
          </button>
          <button
            type="button"
            className={`button btn-fixed-primary ${needsApply || !currentRoot ? '' : 'secondary'}`}
            disabled={busy || !cleaned || pathInvalid}
            onClick={() => scanMutation.mutate()}
            title={
              isSameAsCurrent
                ? 'このフォルダに新しく追加された写真だけを取り込みます（既存解析は保持）'
                : 'このフォルダを対象ライブラリに設定して写真を取り込みます'
            }
          >
            {scanMutation.isPending ? <Spinner size={14} inline /> : null}
            {!currentRoot
              ? 'このフォルダを対象にして取込'
              : needsApply
                ? 'このフォルダへ切替して取込'
                : '新規写真を取込'}
          </button>
        </div>
      </div>

      <p className="library-target-hint">
        {!cleaned ? (
          'まず「参照...」から分類したい写真が入っているフォルダを選んでください。'
        ) : shouldCheck && (!checkReady || check.isFetching) ? (
          <>
            <Spinner size={11} inline /> フォルダと対象ファイル数を確認中...
          </>
        ) : pathInvalid ? (
          <span style={{ color: 'var(--discard)' }}>
            ✕ 指定されたフォルダが見つかりません（パスを確認するか「参照...」から選んでください）
          </span>
        ) : checkReady && check.data?.valid ? (
          <>
            <span style={{ color: 'var(--keep)' }}>✓ フォルダ確認済み</span> · 対象ファイル{' '}
            <b>{check.data.disk_count.toLocaleString()}</b> 件 —
            右のボタンを押すとこのフォルダを対象にして取り込みます
            {settings.data?.include_ai_folders ? '（_AI_ フォルダも対象・_MY_ は除外）' : '（_AI_・_MY_ のフォルダは自動除外）'}
          </>
        ) : (
          '別のフォルダを分類したいときは「参照...」でそのまま切り替えられます。写真を追加したときは「新規写真を取込」を押してください。'
        )}
      </p>
    </article>
  )
}
