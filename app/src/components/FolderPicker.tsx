import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { PreprocessMode } from '../types'
import { isTauri } from '../utils/env'
import { cleanFolderPath, pickFolderDialog } from '../utils/folderDialog'
import { Spinner } from './Spinner'
import { getApiErrorMessage, useToast } from './useToast'

type FolderPickerProps = {
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  label?: string
  countMode?: 'scan' | 'preprocess'
  preprocessMode?: PreprocessMode
  includeVideos?: boolean
  onValidChange?: (valid: boolean | null) => void
}

/**
 * 固定トラック構成のフォルダ選択コンポーネント。
 * 入力欄が横幅いっぱいに伸び、「参照...」「開く」ボタンの横位置がズレない。
 */
export function FolderPicker({
  value,
  onChange,
  disabled,
  label = '対象フォルダ',
  countMode = 'scan',
  preprocessMode = 'incremental',
  includeVideos = false,
  onValidChange,
}: FolderPickerProps) {
  const toast = useToast()
  const cleaned = cleanFolderPath(value)
  const [debouncedPath, setDebouncedPath] = useState(cleaned)

  useEffect(() => {
    const delay = cleaned === '' ? 0 : 320
    const timer = window.setTimeout(() => setDebouncedPath(cleaned), delay)
    return () => window.clearTimeout(timer)
  }, [cleaned])

  const enabled = debouncedPath.length > 0

  const scanCheck = useQuery({
    queryKey: ['scanCheck', debouncedPath, includeVideos],
    queryFn: () => api.scanCheck(debouncedPath, includeVideos),
    enabled: enabled && countMode === 'scan',
  })
  const preprocessCheck = useQuery({
    queryKey: ['preprocessCheck', debouncedPath, preprocessMode],
    queryFn: () => api.preprocessCheck(debouncedPath, preprocessMode),
    enabled: enabled && countMode === 'preprocess',
  })
  const check = countMode === 'preprocess' ? preprocessCheck : scanCheck

  const isUpToDate = enabled && debouncedPath === cleaned && !check.isFetching
  const isValid = isUpToDate ? (check.data?.valid ?? null) : null

  useEffect(() => {
    onValidChange?.(isValid)
  }, [isValid, onValidChange])

  const handlePickFolder = async () => {
    try {
      const path = await pickFolderDialog(cleaned)
      if (path) {
        onChange(path)
        setDebouncedPath(path)
      }
    } catch (err) {
      toast.error(getApiErrorMessage(err), 'フォルダ選択ダイアログを開けませんでした')
    }
  }

  const handleOpenFolder = () => {
    if (!cleaned) return
    api
      .openFolder(cleaned)
      .catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <label className="label" htmlFor="root-path">
        {label}
      </label>
      <div className="path-action-row">
        <input
          id="root-path"
          className="input"
          value={value}
          onChange={(e) => onChange(cleanFolderPath(e.target.value))}
          onKeyDown={(e) => {
            if (e.key === 'Enter') setDebouncedPath(cleaned)
          }}
          placeholder="例: F:\03_Media\00 Album"
          disabled={disabled}
        />
        <div className="path-action-btns">
          {isTauri && (
            <button
              className="button secondary btn-fixed-sm"
              type="button"
              onClick={() => void handlePickFolder()}
              disabled={disabled}
              title="OS のフォルダ選択ダイアログから選ぶ"
            >
              参照...
            </button>
          )}
          <button
            className="button ghost btn-fixed-sm"
            type="button"
            onClick={handleOpenFolder}
            disabled={!cleaned || isValid === false}
            title="このフォルダをエクスプローラーで開く"
          >
            開く
          </button>
        </div>
      </div>

      {/* ステータス行に最小高さを確保し、確認中⇔完了の切替でカード高さが跳ねないようにする */}
      <p className="muted md-body-small" style={{ minHeight: 20 }}>
        {!cleaned ? (
          '「参照...」からフォルダを選ぶか、パスを貼り付けてください（両端の引用符は自動除去されます）。'
        ) : !isUpToDate || check.isFetching ? (
          <>
            <Spinner size={12} inline /> フォルダと対象ファイル数を確認中...
          </>
        ) : check.isError ? (
          <span style={{ color: 'var(--discard)' }}>
            確認エラー: {getApiErrorMessage(check.error)}
          </span>
        ) : check.data && !check.data.valid ? (
          <span style={{ color: 'var(--discard)' }}>
            ✕ フォルダが見つかりません（パスを確認するか「参照...」から選んでください）
          </span>
        ) : preprocessCheck.data?.valid && countMode === 'preprocess' ? (
          <>
            <span style={{ color: 'var(--keep)' }}>✓ 確認済み</span> · 全{' '}
            <b>{preprocessCheck.data.all_files.toLocaleString()}</b> 件 ／ 振り分け対象{' '}
            <b>{preprocessCheck.data.total.toLocaleString()}</b> 件（画像{' '}
            {preprocessCheck.data.pictures.toLocaleString()} ・ 動画{' '}
            {preprocessCheck.data.movies.toLocaleString()} ・ その他{' '}
            {preprocessCheck.data.others.toLocaleString()}） ／ 振分済み{' '}
            {preprocessCheck.data.already_sorted.toLocaleString()} 件
          </>
        ) : scanCheck.data?.valid && countMode === 'scan' ? (
          <>
            <span style={{ color: 'var(--keep)' }}>✓ 確認済み</span> · 対象ファイル{' '}
            <b>{scanCheck.data.disk_count.toLocaleString()}</b> 件
            {scanCheck.data.total > 0
              ? `（登録済み ${scanCheck.data.total.toLocaleString()} 件` +
                (scanCheck.data.total > (scanCheck.data.scan_scope ?? scanCheck.data.total)
                  ? `、うち対象外（_AI_・_MY_）${(scanCheck.data.total - (scanCheck.data.scan_scope ?? 0)).toLocaleString()} 件`
                  : '') +
                ((scanCheck.data.new_on_disk ?? 0) > 0
                  ? ` / 未取込 +${(scanCheck.data.new_on_disk ?? 0).toLocaleString()} 件`
                  : '') +
                ` / 未解析 ${scanCheck.data.unprocessed.toLocaleString()} 件）`
              : '（新規取り込み対象）'}
          </>
        ) : null}
      </p>
    </div>
  )
}
