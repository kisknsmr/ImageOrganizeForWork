import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router-dom'
import type { PreviewTarget } from '../types'
import { PhotoPreviewContext, type OpenPreviewOptions } from './photoPreviewStore'

type PreviewState = {
  activeItem: PreviewTarget | null
  items: PreviewTarget[]
  groupTitle?: string
}

const EMPTY_STATE: PreviewState = { activeItem: null, items: [], groupTitle: undefined }

export function PhotoPreviewProvider({ children }: { children: ReactNode }) {
  const location = useLocation()
  const [state, setState] = useState<PreviewState>(EMPTY_STATE)
  const [prevPath, setPrevPath] = useState(location.pathname)

  // ページ遷移時は右インスペクターを自動クローズ（ギャラリー等の既存ペインと二重表示を防ぐ）
  if (prevPath !== location.pathname) {
    setPrevPath(location.pathname)
    if (state.activeItem !== null) {
      setState(EMPTY_STATE)
    }
  }

  const openPreview = useCallback((item: PreviewTarget, opts?: OpenPreviewOptions) => {
    const list = opts?.items && opts.items.length > 0 ? opts.items : [item]
    setState({
      activeItem: item,
      items: list,
      groupTitle: opts?.groupTitle,
    })
  }, [])

  const closePreview = useCallback(() => {
    setState(EMPTY_STATE)
  }, [])

  const activeIndex = useMemo(() => {
    if (!state.activeItem) return -1
    return state.items.findIndex((x) => x.id === state.activeItem!.id)
  }, [state.activeItem, state.items])

  const canPrev = activeIndex > 0
  const canNext = activeIndex >= 0 && activeIndex < state.items.length - 1

  const goPrev = useCallback(() => {
    setState((prev) => {
      if (!prev.activeItem) return prev
      const idx = prev.items.findIndex((x) => x.id === prev.activeItem!.id)
      if (idx <= 0) return prev
      return { ...prev, activeItem: prev.items[idx - 1] }
    })
  }, [])

  const goNext = useCallback(() => {
    setState((prev) => {
      if (!prev.activeItem) return prev
      const idx = prev.items.findIndex((x) => x.id === prev.activeItem!.id)
      if (idx < 0 || idx >= prev.items.length - 1) return prev
      return { ...prev, activeItem: prev.items[idx + 1] }
    })
  }, [])

  // インスペクターが開いている間の ESC / 左右キー操作（入力フォーカス中は邪魔しない）
  useEffect(() => {
    if (!state.activeItem) return
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return
      }
      if (e.key === 'Escape') {
        closePreview()
      } else if (e.key === 'ArrowLeft' && canPrev) {
        e.preventDefault()
        goPrev()
      } else if (e.key === 'ArrowRight' && canNext) {
        e.preventDefault()
        goNext()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [state.activeItem, canPrev, canNext, closePreview, goPrev, goNext])

  const value = useMemo(
    () => ({
      activeItem: state.activeItem,
      groupTitle: state.groupTitle,
      items: state.items,
      activeIndex,
      isOpen: state.activeItem !== null,
      openPreview,
      closePreview,
      goPrev,
      goNext,
      canPrev,
      canNext,
    }),
    [state, activeIndex, openPreview, closePreview, goPrev, goNext, canPrev, canNext],
  )

  return <PhotoPreviewContext.Provider value={value}>{children}</PhotoPreviewContext.Provider>
}
