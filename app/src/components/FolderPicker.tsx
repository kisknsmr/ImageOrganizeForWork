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
  /** そのまま実行してよいか。確認中は null。振り分けでは、分けるファイルがあるときだけ true */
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

  const sortCheck = countMode === 'preprocess' && isValid ? preprocessCheck.data : undefined
  const canRun = sortCheck ? !sortCheck.sorted_parent && sortCheck.total > 0 : isValid

  useEffect(() => {
    onValidChange?.(canRun)
  }, [canRun, onValidChange])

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
        ) : sortCheck?.sorted_parent ? (
          <span style={{ color: 'var(--ink)' }}>
            ここは振り分け済みのフォルダの中です。1 つ上を選んでください:{' '}
            <button
              type="button"
              className="link-button"
              style={{ textDecoration: 'underline' }}
              disabled={disabled}
              onClick={() => onChange(sortCheck.sorted_parent ?? '')}
            >
              {sortCheck.sorted_parent} を選ぶ
            </button>
          </span>
        ) : sortCheck && sortCheck.total === 0 ? (
          <>
            <span style={{ color: 'var(--keep)' }}>✓ 確認済み</span> · 新しく分けるファイルはありません
            {sortCheck.full
              ? `（${sortCheck.already_sorted.toLocaleString()} 件は、もう正しい場所にあります）`
              : '（01 / 02 / 03 の中は数えていません）'}
          </>
        ) : sortCheck ? (
          <>
            <span style={{ color: 'var(--keep)' }}>✓ 確認済み</span> · これから分けるファイル{' '}
            <b>{sortCheck.total.toLocaleString()}</b> 件（画像 {sortCheck.pictures.toLocaleString()} ・ 動画{' '}
            {sortCheck.movies.toLocaleString()} ・ その他 {sortCheck.others.toLocaleString()}）
            {sortCheck.already_sorted > 0 &&
              ` ／ もう正しい場所にある ${sortCheck.already_sorted.toLocaleString()} 件`}
          </>
        ) : scanCheck.data?.valid && countMode === 'scan' ? (
          <>
            <span style={{ color: 'var(--keep)' }}>✓ 確認済み</span> ·{' '}
            {scanCheck.data.total === 0 ? (
              <>
                写真 <b>{scanCheck.data.disk_count.toLocaleString()}</b> 件（まだ取り込んでいません）
              </>
            ) : (
              <>
                ライブラリ <b>{scanCheck.data.total.toLocaleString()}</b> 件（まだ仕分けていない{' '}
                {scanCheck.data.unsorted.toLocaleString()} ・ 仕分け済み{' '}
                {(scanCheck.data.total - scanCheck.data.unsorted).toLocaleString()}）
                {scanCheck.data.unprocessed > 0 &&
                  ` ／ 重複・ブレの解析がまだ ${scanCheck.data.unprocessed.toLocaleString()} 件`}
              </>
            )}
            {scanCheck.data.total > 0 && scanCheck.data.new_on_disk + scanCheck.data.missing_on_disk > 0 && (
              <span style={{ display: 'block', color: 'var(--amber-hi)' }}>
                フォルダと違うところがあります:
                {scanCheck.data.new_on_disk > 0 &&
                  ` まだ取り込んでいない写真 ${scanCheck.data.new_on_disk.toLocaleString()} 件`}
                {scanCheck.data.missing_on_disk > 0 &&
                  ` 元の場所に無い写真 ${scanCheck.data.missing_on_disk.toLocaleString()} 件`}
                。「新規写真を取り込む（差分）」で合わせます。
              </span>
            )}
          </>
        ) : null}
      </p>
    </div>
  )
}
