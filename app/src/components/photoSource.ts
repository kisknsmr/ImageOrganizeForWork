import { createContext } from 'react'
import { api } from '../api/client'

type PhotoSource = {
  thumb: (id: number) => string
  large: (id: number, maxSize?: number) => string
}

/**
 * 写真の絵をどこから取るか。ふつうはライブラリから。
 * 鍵付きフォルダの画面だけ、同じ一覧・同じ大きく見る窓で、しまってある写真を出すために差し替える。
 */
export const PhotoSourceContext = createContext<PhotoSource>({
  thumb: api.thumbnailUrl,
  large: api.previewUrl,
})
