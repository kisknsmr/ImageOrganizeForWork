import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'

/**
 * 掃除・品質チェックの問い合わせ。
 *
 * ホーム・集計・各画面で同じものを使う。queryKey がずれると、数秒かかる調べものを
 * 画面ごとにやり直してしまうため、ここにまとめる。
 */

/** 時間のかかる調べものを、やり直さずに使い回す時間。写真を動かしたときは、その場で取り直す */
const KEEP_MS = 10 * 60_000

/** 似た写真の組（全写真を見比べるので数秒かかる） */
export function useSimilarGroups(distance: number, enabled = true) {
  return useQuery({
    queryKey: ['similar', distance],
    queryFn: () => api.similar(distance),
    enabled,
    staleTime: KEEP_MS,
    gcTime: KEEP_MS * 3,
    refetchOnWindowFocus: false,
  })
}

/** 中身が同じ写真の組 */
export function useDuplicateGroups(enabled = true) {
  return useQuery({
    queryKey: ['duplicates'],
    queryFn: api.duplicates,
    enabled,
    refetchOnWindowFocus: false,
  })
}

/** くっきり度が threshold 未満の写真 */
export function useBlurryPhotos(threshold: number, enabled = true) {
  return useQuery({
    queryKey: ['blurry', threshold],
    queryFn: () => api.blurry(threshold),
    enabled,
  })
}

/** 空フォルダ（外付けドライブでは、最初に見て回るのに十数秒かかる） */
export function useEmptyFolders(rootPath: string, enabled = true) {
  return useQuery({
    queryKey: ['emptyDirsCheck', rootPath],
    queryFn: () => api.emptyDirsCheck(rootPath),
    enabled: enabled && rootPath !== '',
    staleTime: KEEP_MS,
    gcTime: KEEP_MS * 3,
    refetchOnWindowFocus: false,
  })
}

/** ホームと集計で使う 4 つの件数。しきい値は各画面の初期値と同じにして、同じ数を出す */
export function useCleanupSummary() {
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  const defaults = settings.data?.defaults
  const duplicates = useDuplicateGroups()
  return {
    settings,
    duplicates,
    // 先頭だけ比べた段階では、まだ「同じ」と言い切れない
    duplicatesNote: duplicates.data?.pending_full_hash
      ? '中身が同じかもしれない写真です。開くと最後まで見比べます'
      : '中身がまったく同じ写真です',
    blurry: useBlurryPhotos(defaults?.blur_threshold ?? 50, settings.isSuccess),
    similar: useSimilarGroups(defaults?.similarity_threshold ?? 5, settings.isSuccess),
    emptyFolders: useEmptyFolders(settings.data?.root_path ?? ''),
  }
}
