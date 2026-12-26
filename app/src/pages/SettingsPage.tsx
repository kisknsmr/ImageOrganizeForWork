import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { QueryState } from '../components/QueryState'
import { Spinner } from '../components/Spinner'
import { useClearLibrary } from '../components/useClearLibrary'
import { getApiErrorMessage, useToast } from '../components/useToast'
import { isTauri } from '../utils/env'
import { cleanFolderPath, pickFolderDialog } from '../utils/folderDialog'

export function SettingsPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const clearLibrary = useClearLibrary()
  const [trashFolderInput, setTrashFolderInput] = useState<string | null>(null)

  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  const trashFolder = trashFolderInput ?? settings.data?.trash_folder ?? ''

  const saveMutation = useMutation({
    mutationFn: (folder: string) => api.updateSettings({ trash_folder: folder }),
    onSuccess: async () => {
      toast.success('設定を保存しました', '設定')
      setTrashFolderInput(null)
      await settings.refetch()
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '設定の保存に失敗しました')
    },
  })

  const aiFoldersMutation = useMutation({
    mutationFn: (enabled: boolean) => api.updateSettings({ include_ai_folders: enabled }),
    onSuccess: (res) => {
      toast.success(
        res.include_ai_folders ? '_AI_ フォルダも自動分類の対象にします' : '_AI_ フォルダを自動分類の対象から外しました',
        '開発者モード',
      )
      // 対象の範囲が変わると、件数・AI 分類の候補・取り込みの確認結果がすべて変わる
      queryClient.invalidateQueries()
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error), '開発者モードを切り替えられませんでした')
    },
  })

  const data = settings.data

  return (
    <section className="page">
      <header className="page-header ai-header-row">
        <div>
          <h2>設定</h2>
          <p className="page-subtitle">ライブラリ情報・ゴミ箱フォルダ・判定しきい値の既定値を確認・変更できます。</p>
        </div>
        <span className="status-chip">
          <span className="status-dot" />
          {data ? `PhotoSortX v${data.version}` : '読み込み中...'}
        </span>
      </header>

      <QueryState
        isLoading={settings.isPending}
        isError={settings.isError}
        error={settings.error}
        isEmpty={false}
        loadingMessage="設定を読み込み中..."
      />

      {data && (
        <>
          <article className="card">
            <h3>ライブラリ情報</h3>
            <div className="kpi-grid cols-4">
              <div className="kpi-tile inset">
                <p className="kpi-label">登録ファイル</p>
                <p className="stat-value">{data.stats.total.toLocaleString()}</p>
              </div>
              <div className="kpi-tile inset">
                <p className="kpi-label">重複・ブレ解析済</p>
                <p className="stat-value">{data.stats.analyzed.toLocaleString()}</p>
              </div>
              <div className="kpi-tile inset">
                <p className="kpi-label">未解析</p>
                <p className="stat-value">{data.stats.unprocessed.toLocaleString()}</p>
              </div>
              <div className="kpi-tile inset">
                <p className="kpi-label">ゴミ箱</p>
                <p className="stat-value">{data.stats.trashed.toLocaleString()}</p>
              </div>
            </div>
            <p className="muted md-body-small">
              対象フォルダ: <span className="mono">{data.root_path ?? '未設定'}</span>
            </p>
            <p className="muted md-body-small">
              データベース: <span className="mono">{data.db_name}</span>
            </p>
          </article>

          <article className="card">
            <h3>ゴミ箱フォルダ（退避先）</h3>
            <div className="path-action-row">
              <input
                className="input"
                value={trashFolder}
                onChange={(e) => setTrashFolderInput(cleanFolderPath(e.target.value))}
                placeholder="ゴミ箱の移動先フォルダ"
                disabled={saveMutation.isPending}
              />
              <div className="path-action-btns">
                {isTauri && (
                  <button
                    className="button secondary btn-fixed-sm"
                    type="button"
                    disabled={saveMutation.isPending}
                    onClick={async () => {
                      try {
                        const picked = await pickFolderDialog(trashFolder)
                        if (picked) setTrashFolderInput(picked)
                      } catch (err) {
                        toast.error(getApiErrorMessage(err), 'フォルダ選択ダイアログを開けませんでした')
                      }
                    }}
                  >
                    参照...
                  </button>
                )}
                <button
                  className="button ghost btn-fixed-sm"
                  type="button"
                  disabled={!trashFolder.trim()}
                  onClick={() => {
                    api
                      .openFolder(cleanFolderPath(trashFolder))
                      .catch((err) => toast.error(getApiErrorMessage(err), 'フォルダを開けませんでした'))
                  }}
                >
                  開く
                </button>
                <button
                  className="button btn-fixed-sm"
                  disabled={
                    saveMutation.isPending ||
                    !cleanFolderPath(trashFolder) ||
                    cleanFolderPath(trashFolder) === data.trash_folder
                  }
                  onClick={() => saveMutation.mutate(cleanFolderPath(trashFolder))}
                >
                  {saveMutation.isPending ? <Spinner size={14} inline /> : null}
                  保存
                </button>
              </div>
            </div>
          </article>

          <article className="card">
            <h3>開発者モード</h3>
            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={data.include_ai_folders}
                disabled={aiFoldersMutation.isPending}
                onChange={(e) => aiFoldersMutation.mutate(e.target.checked)}
              />
              <span>_AI_ フォルダも自動分類の対象にする（分類のやり直し用）</span>
            </label>
            <p className="muted md-body-small">
              ON にすると、AI が分類した _AI_ フォルダの中も「自動分類（AI）」の対象になります。
              行き先が同じ写真は動かさず、違う写真だけを移します。
            </p>
            <p className="muted md-body-small">
              自分で作ったフォルダ（名前の先頭が _MY_）は、ON にしても対象になりません。
            </p>
            <p className="muted md-body-small">
              取り込みと、重複・ピンボケ・類似・低容量のチェックは、この設定に関係なく _AI_・_MY_ フォルダも対象です。
              人物フォルダ（_AI_人物_）は、同じ写真を二重に数えないよう対象外です。
            </p>
          </article>

          <article className="card">
            <h3>しきい値（既定値）</h3>
            <p className="muted md-body-small">ピンボケ: くっきり度 {data.defaults.blur_threshold} 未満</p>
            <p className="muted md-body-small">
              類似距離: {data.defaults.similarity_threshold}（最大 {data.defaults.max_similarity_distance}）
            </p>
            <p className="muted md-body-small">低容量しきい値: {data.defaults.min_file_size_kb} KB</p>
          </article>

          <article className="card">
            <h3>対応拡張子</h3>
            <p className="muted md-body-small">
              画像 ({data.extensions.image.length}): {data.extensions.image.join(', ')}
            </p>
            <p className="muted md-body-small">
              動画 ({data.extensions.video.length}): {data.extensions.video.join(', ')}
            </p>
          </article>

          <article className="card danger-zone">
            <h3>ライブラリのリセット（最初からやり直す）</h3>
            <p className="muted md-body-small">
              取り込んだファイル記録・サムネイル・AI 特徴解析・顔認識/人物・EXIF キャッシュ・対象フォルダ設定を完全に初期化します。
              <strong>ディスク上の画像・動画ファイルは一切削除されません</strong>（ゴミ箱の復元記録も保護されます）。
            </p>
            <div className="row">
              <button
                className="button danger"
                type="button"
                disabled={clearLibrary.isPending || (data.stats.total === 0 && !data.root_path)}
                onClick={() =>
                  clearLibrary.clear('all', {
                    total: data.stats.total,
                    rootPath: data.root_path,
                  })
                }
              >
                {clearLibrary.isPending ? <Spinner size={14} inline /> : null}
                ライブラリを完全リセット（{data.stats.total.toLocaleString()} 件）
              </button>
            </div>
          </article>
        </>
      )}
    </section>
  )
}
