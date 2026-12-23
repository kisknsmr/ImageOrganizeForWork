import { useState } from 'react'
import { api } from '../api/client'

type ThumbProps = {
  id: number
  alt: string
  /** 小さい枠で使うとき、開けない写真の説明を短くする */
  compact?: boolean
  /** 大きく出すとき、元の写真から作る画像の長辺（px）。省くと一覧用の小さい画像を使う */
  maxSize?: number
}

/** 一覧用の小さい写真。開けないときは、壊れた絵の代わりに説明を出す */
export function Thumb({ id, alt, compact = false, maxSize }: ThumbProps) {
  const [brokenId, setBrokenId] = useState<number | null>(null)

  if (brokenId === id) {
    return (
      <div className="thumb-broken" role="img" aria-label={`${alt}（画像を開けません）`} title="画像を開けません">
        <b aria-hidden="true">!</b>
        {!compact && <small>画像を開けません</small>}
      </div>
    )
  }
  return (
    <img
      src={maxSize ? api.previewUrl(id, maxSize) : api.thumbnailUrl(id)}
      alt={alt}
      loading="lazy"
      onError={() => setBrokenId(id)}
    />
  )
}
