import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import type { LibraryClearScope } from '../types'
import { getApiErrorMessage, useToast } from './useToast'

/**
 * 前回の読み込み記録を消す操作。Home と Settings の両方から呼ぶ。
 *
 * 破壊的に見える操作なので、実行前に「何が消えて何が消えないか」を確認させる。
 */
export function useClearLibrary() {
  const toast = useToast()
  const queryClient = useQueryClient()

  const mutation = useMutation({
    mutationFn: (scope: LibraryClearScope) => api.libraryClear(scope),
    onSuccess: (res) => {
      const kept = res.kept_trash > 0 ? `（ゴミ箱の ${res.kept_trash} 件は保護しました）` : ''
      toast.success(
        `ライブラリをリセットしました（${res.deleted.toLocaleString()} 件の記録を消去）${kept}`,
        'Library Reset',
      )
      // 件数・一覧・AI・人物・フォルダ候補がすべて変わるので全体を無効化する
      queryClient.invalidateQueries()
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), 'ライブラリのリセットに失敗しました')
    },
  })

  const clear = (scope: LibraryClearScope, context: { total?: number; rootPath?: string | null }) => {
    const target =
      scope === 'all'
        ? 'これまでに読み込んだ【すべての】ライブラリ記録'
        : `「${context.rootPath ?? '現在のライブラリ'}」のライブラリ記録`
    const count = context.total != null ? `${context.total.toLocaleString()} 件の` : ''

    const confirmed = window.confirm(
      `${target}をリセットして最初からやり直せる状態にします。\n\n` +
        `・${count}ファイル記録・サムネイル・AI特徴解析・顔認識/人物・EXIFキャッシュと選択中フォルダが消去されます\n` +
        '・ディスク上の写真・動画ファイル自体は一切削除されません\n' +
        '・ゴミ箱に退避したファイルの記録は復元用に残します\n\n' +
        'リセットを実行しますか？',
    )
    if (confirmed) mutation.mutate(scope)
  }

  return { clear, isPending: mutation.isPending }
}
