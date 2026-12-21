import { createContext, useContext } from 'react'
import type { PreviewTarget } from '../types'

export type OpenPreviewOptions = {
  /** 同じカテゴリー・人物・イベント内の写真一覧（←/→ で連続プレビュー可能） */
  items?: PreviewTarget[]
  /** グループ名・カテゴリー名などの見出し */
  groupTitle?: string
}

export type PhotoPreviewContextValue = {
  activeItem: PreviewTarget | null
  groupTitle?: string
  items: PreviewTarget[]
  activeIndex: number
  isOpen: boolean
  openPreview: (item: PreviewTarget, opts?: OpenPreviewOptions) => void
  closePreview: () => void
  goPrev: () => void
  goNext: () => void
  canPrev: boolean
  canNext: boolean
}

export const PhotoPreviewContext = createContext<PhotoPreviewContextValue | null>(null)

export function usePhotoPreview(): PhotoPreviewContextValue {
  const ctx = useContext(PhotoPreviewContext)
  if (!ctx) {
    throw new Error('usePhotoPreview must be used within PhotoPreviewProvider')
  }
  return ctx
}
