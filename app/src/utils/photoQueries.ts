import type { QueryClient } from '@tanstack/react-query'

/** 写真を捨てる・戻す・移すと、中身が変わる一覧と件数 */
const PHOTO_QUERIES = [
  'stats',
  'files',
  'manual-files',
  'trash-items',
  'folders',
  'browse-folders',
  'browse-photos',
  'bulk-folders',
  'duplicates',
  'similar',
  'blurry',
  'tiny',
]

/**
 * 写真の場所が変わったあと、関係する一覧を取り直す。
 *
 * @param except 画面側で先に書き換えた一覧。取り直すと数秒待つので外す
 */
export function refreshPhotoQueries(queryClient: QueryClient, except?: string) {
  for (const key of PHOTO_QUERIES) {
    if (key !== except) void queryClient.invalidateQueries({ queryKey: [key] })
  }
  // 空フォルダ探しは時間がかかる。印だけ付けておき、次に画面を開いたときに調べ直す
  void queryClient.invalidateQueries({ queryKey: ['emptyDirsCheck'], refetchType: 'none' })
}
