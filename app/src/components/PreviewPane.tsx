import { useQuery } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { api } from '../api/client'
import type { PreviewTarget } from '../types'
import { formatFileSize, formatTimestamp, parentFolder } from '../utils/format'
import { getApiErrorMessage, useToast } from './useToast'

type PreviewPaneProps = {
  /** 選択中のファイル。null なら固定枠プレースホルダーを出す */
  item: PreviewTarget | null
  emptyMessage?: string
  /** グループ名・カテゴリー名などのコンテキスト見出し */
  groupTitle?: string
  /** リスト内位置表示（例: "3 / 12"） */
  positionLabel?: string
  onPrev?: () => void
  onNext?: () => void
  canPrev?: boolean
  canNext?: boolean
  onClose?: () => void
  /** ドッキングインスペクターとして表示するか */
  docked?: boolean
  /** 任意の追加アクション（例: クロス引き寄せの除外トグル） */
  extraAction?: ReactNode
}

const TRIAGE_LABEL: Record<string, string> = {
  keep: '残す',
  discard: '捨てる候補',
  skip: 'あとで',
}

/**
 * 大きめの固定 4:3 画像フレーム＋EXIF・撮影設定・GPS・ファイル詳細を表示するプレビューペイン。
 * 画像クリックで全画面拡大ライトボックスが開き、親フォルダをエクスプローラーで直接開ける。
 */
export function PreviewPane({
  item,
  emptyMessage = '写真を押すと、ここに大きく出ます。選ぶときは、写真の左上の四角を押します。',
  groupTitle,
  positionLabel,
  onPrev,
  onNext,
  canPrev = false,
  canNext = false,
  onClose,
  docked = false,
  extraAction,
}: PreviewPaneProps) {
  const toast = useToast()
  const [lightboxOpen, setLightboxOpen] = useState(false)
  const [brokenId, setBrokenId] = useState<number | null>(null)

  const info = useQuery({
    queryKey: ['file-info', item?.id],
    queryFn: () => api.fileInfo(item!.id),
    enabled: item != null,
  })

  // ライトボックス表示中の ESC / 矢印キー操作
  useEffect(() => {
    if (!lightboxOpen) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setLightboxOpen(false)
      } else if (e.key === 'ArrowLeft' && canPrev && onPrev) {
        e.preventDefault()
        onPrev()
      } else if (e.key === 'ArrowRight' && canNext && onNext) {
        e.preventDefault()
        onNext()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [lightboxOpen, canPrev, canNext, onPrev, onNext])

  const paneClass = docked ? 'preview-pane preview-pane-docked' : 'preview-pane'

  if (!item) {
    return (
      <aside className={paneClass} aria-label="プレビュー">
        <div className="preview-head">
          <h3 className="section-title preview-filename muted">プレビュー</h3>
          {onClose && (
            <button
              type="button"
              className="icon-button"
              onClick={onClose}
              title="プレビューを閉じる (Esc)"
              aria-label="プレビューを閉じる"
            >
              ×
            </button>
          )}
        </div>
        <div className="preview-media-box">
          <p className="preview-media-placeholder">{emptyMessage}</p>
        </div>
        <dl className="preview-info">
          <div className="preview-row">
            <dt>撮影日時</dt>
            <dd>—</dd>
          </div>
          <div className="preview-row">
            <dt>カメラ</dt>
            <dd>—</dd>
          </div>
          <div className="preview-row">
            <dt>画像サイズ</dt>
            <dd>—</dd>
          </div>
          <div className="preview-row">
            <dt>ファイルサイズ</dt>
            <dd>—</dd>
          </div>
        </dl>
      </aside>
    )
  }

  const data = info.data
  const isVideo = (data?.content_type ?? item.content_type) === 'video'
  const size = data?.size ?? item.size ?? 0
  const mtime = data?.mtime ?? item.mtime ?? 0
  const missing = data != null && !data.exists
  const triage = data?.triage_status ?? item.triage_status
  const blurScore = data?.blur_score ?? item.blur_score
  const qualityScore = data?.quality_score ?? item.quality_score
  const extLabel = (data?.extension || item.extension || (isVideo ? '動画' : '画像')).toUpperCase()

  const megapixels =
    data?.width && data?.height ? ((data.width * data.height) / 1_000_000).toFixed(1) : null
  const dimensionText =
    data?.width && data?.height
      ? `${data.width.toLocaleString()} × ${data.height.toLocaleString()} px${megapixels ? ` (${megapixels} MP)` : ''}`
      : info.isPending
        ? '読み込み中...'
        : '—'

  const exposureParts = [
    data?.focal_length,
    data?.aperture,
    data?.shutter_speed,
    data?.iso ? `ISO ${data.iso}` : null,
  ].filter(Boolean)
  const exposureText = exposureParts.length > 0 ? exposureParts.join(' · ') : null

  const gpsText =
    data?.lat != null && data?.lon != null
      ? data.place_name
        ? `${data.place_name} (${data.lat.toFixed(4)}, ${data.lon.toFixed(4)})`
        : `${data.lat.toFixed(5)}, ${data.lon.toFixed(5)}`
      : null

  const parentDir = parentFolder(item.path)

  const handleOpenFolder = () => {
    api
      .openFolder(parentDir)
      .catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
  }

  return (
    <>
      <aside className={paneClass} aria-label="写真プレビューと詳細">
        <div className="preview-head">
          <div className="preview-head-title">
            {(groupTitle || item.contextLabel) && (
              <p className="preview-context-label" title={groupTitle || item.contextLabel}>
                {groupTitle || item.contextLabel}
                {item.contextBadge && <span className="preview-context-badge">{item.contextBadge}</span>}
              </p>
            )}
            <h3 className="section-title preview-filename" title={item.filename}>
              {item.filename}
            </h3>
          </div>

          <div className="preview-head-actions">
            {(onPrev || onNext) && (
              <div className="preview-nav-group">
                <button
                  type="button"
                  className="icon-button"
                  disabled={!canPrev}
                  onClick={onPrev}
                  title="前の写真 (←)"
                  aria-label="前の写真"
                >
                  ‹
                </button>
                {positionLabel && <span className="preview-pos">{positionLabel}</span>}
                <button
                  type="button"
                  className="icon-button"
                  disabled={!canNext}
                  onClick={onNext}
                  title="次の写真 (→)"
                  aria-label="次の写真"
                >
                  ›
                </button>
              </div>
            )}
            {onClose && (
              <button
                type="button"
                className="icon-button"
                onClick={onClose}
                title="プレビューを閉じる (Esc)"
                aria-label="プレビューを閉じる"
              >
                ×
              </button>
            )}
          </div>
        </div>

        {brokenId === item.id ? (
          <div className="preview-media-box">
            <p className="preview-media-placeholder">
              画像を開けません。
              <br />
              壊れているか、写真ではないファイルの可能性があります。
            </p>
          </div>
        ) : (
          <button
            type="button"
            className="preview-media-box preview-media-trigger"
            onClick={() => setLightboxOpen(true)}
            title="クリックで全画面拡大表示"
          >
            <img src={api.previewUrl(item.id, 1400)} alt={item.filename} onError={() => setBrokenId(item.id)} />
            <span className="preview-zoom-hint">クリックで拡大</span>
          </button>
        )}

        {extraAction && <div className="preview-extra-action">{extraAction}</div>}

        {missing && (
          <p className="preview-missing">
            ファイルが見つかりません（移動または削除された可能性があります）
          </p>
        )}

        {/* 撮影・EXIF 情報 */}
        <div className="preview-section">
          <p className="kpi-label">撮影・カメラ情報</p>
          <dl className="preview-info">
            <div className="preview-row">
              <dt>撮影日時</dt>
              <dd title={data?.taken_at ? formatTimestamp(data.taken_at) : undefined}>
                {data?.taken_at ? formatTimestamp(data.taken_at) : info.isPending ? '読込中...' : '—'}
              </dd>
            </div>
            <div className="preview-row">
              <dt>カメラ</dt>
              <dd title={data?.camera ?? undefined}>{data?.camera ?? '—'}</dd>
            </div>
            <div className="preview-row">
              <dt>撮影設定</dt>
              <dd title={exposureText ?? undefined}>{exposureText ?? '—'}</dd>
            </div>
            {data?.lens && (
              <div className="preview-row">
                <dt>レンズ</dt>
                <dd title={data.lens}>{data.lens}</dd>
              </div>
            )}
            {gpsText && (
              <div className="preview-row">
                <dt>場所 / GPS</dt>
                <dd title={gpsText}>{gpsText}</dd>
              </div>
            )}
          </dl>
        </div>

        {/* ファイル・解析情報 */}
        <div className="preview-section">
          <p className="kpi-label">ファイル詳細</p>
          <dl className="preview-info">
            <div className="preview-row">
              <dt>{isVideo ? '解像度' : '画像サイズ'}</dt>
              <dd title={dimensionText}>{dimensionText}</dd>
            </div>
            <div className="preview-row">
              <dt>サイズ</dt>
              <dd>{size > 0 ? formatFileSize(size) : '—'}</dd>
            </div>
            <div className="preview-row">
              <dt>形式</dt>
              <dd>{extLabel}</dd>
            </div>
            <div className="preview-row">
              <dt>更新日時</dt>
              <dd>{mtime > 0 ? formatTimestamp(mtime) : '—'}</dd>
            </div>
            {triage && (
              <div className="preview-row">
                <dt>判定</dt>
                <dd>{TRIAGE_LABEL[triage] ?? triage}</dd>
              </div>
            )}
            {(typeof qualityScore === 'number' || typeof blurScore === 'number') && (
              <div className="preview-row">
                <dt>画質</dt>
                <dd>
                  {typeof qualityScore === 'number' ? `品質 ${qualityScore.toFixed(2)}` : ''}
                  {typeof qualityScore === 'number' && typeof blurScore === 'number' ? ' · ' : ''}
                  {typeof blurScore === 'number' ? `くっきり度 ${Math.round(blurScore)}` : ''}
                </dd>
              </div>
            )}
          </dl>
        </div>

        <div className="preview-path">
          <div className="preview-path-head">
            <p className="kpi-label">保存場所</p>
            <button
              type="button"
              className="wb-btn"
              onClick={handleOpenFolder}
              title={`「${parentDir}」をエクスプローラーで開く`}
            >
              フォルダを開く
            </button>
          </div>
          <p className="mono preview-path-text" title={item.path}>
            {item.path}
          </p>
        </div>
      </aside>

      {lightboxOpen &&
        createPortal(
          <div
            className="lightbox-backdrop"
            role="dialog"
            aria-modal="true"
            aria-label={`拡大プレビュー: ${item.filename}`}
            onClick={() => setLightboxOpen(false)}
          >
            <div className="lightbox-stage" onClick={(e) => e.stopPropagation()}>
              <div className="lightbox-head">
                <span className="lightbox-title" title={item.path}>
                  {item.filename}
                </span>
                <div className="lightbox-controls">
                  {(onPrev || onNext) && (
                    <>
                      <button
                        type="button"
                        className="wb-btn"
                        disabled={!canPrev}
                        onClick={onPrev}
                      >
                        ← 前へ
                      </button>
                      {positionLabel && <span className="preview-pos">{positionLabel}</span>}
                      <button
                        type="button"
                        className="wb-btn"
                        disabled={!canNext}
                        onClick={onNext}
                      >
                        次へ →
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    className="wb-btn"
                    onClick={() => setLightboxOpen(false)}
                  >
                    閉じる (Esc)
                  </button>
                </div>
              </div>

              <div className="lightbox-media">
                <img src={api.previewUrl(item.id, 2560)} alt={item.filename} />
              </div>

              <div className="lightbox-meta">
                {data?.taken_at && <span>撮影: <b>{formatTimestamp(data.taken_at)}</b></span>}
                {data?.camera && <span>カメラ: <b>{data.camera}</b></span>}
                {exposureText && <span>設定: <b>{exposureText}</b></span>}
                <span>サイズ: <b>{dimensionText}</b></span>
                {size > 0 && <span>容量: <b>{formatFileSize(size)}</b></span>}
                {gpsText && <span>場所: <b>{gpsText}</b></span>}
              </div>
            </div>
          </div>,
          document.body,
        )}
    </>
  )
}
