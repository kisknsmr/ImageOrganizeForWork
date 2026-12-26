import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api/client'
import { GroupViewer } from '../../components/GroupViewer'
import { PhotoGrid } from '../../components/PhotoGrid'
import { PhotoSourceContext } from '../../components/photoSource'
import { QueryState } from '../../components/QueryState'
import { SelectAllButton } from '../../components/SelectAllButton'
import { Spinner } from '../../components/Spinner'
import { useJobStatus } from '../../components/useJobStatus'
import { useToast } from '../../components/useToast'
import { ViewMenu } from '../../components/ViewMenu'
import { useViewMode } from '../../hooks/useViewMode'
import { formatDate, formatFileSize, parentFolder, shortFolder } from '../../utils/format'
import { ChangePassword } from './ChangePassword'
import { plainError, type VaultVM } from './useVault'

/** 一度に並べる枚数 */
const STEP = 200

/** 開いている間: 見る・元の場所へ戻す */
export function OpenStep({ vm, bySpareKey }: { vm: VaultVM; bySpareKey: boolean }) {
  const { items, itemsQuery, unreadable } = vm
  const token = vm.token ?? ''
  const toast = useToast()
  const queryClient = useQueryClient()
  const view = useViewMode('vault')
  const { jobRunning } = useJobStatus()
  const [selected, setSelected] = useState<number[]>([])
  const [viewing, setViewing] = useState<number | null>(null)
  const [shown, setShown] = useState(STEP)
  const [changing, setChanging] = useState(bySpareKey)

  const source = useMemo(
    () => ({
      thumb: (id: number) => api.vaultThumbnailUrl(token, id),
      large: (id: number, maxSize?: number) => api.vaultPreviewUrl(token, id, maxSize),
    }),
    [token],
  )
  const photos = useMemo(() => items.map((item) => ({ ...item, extension: '', status: 'locked' })), [items])
  const ids = useMemo(() => items.map((item) => item.id), [items])
  // 戻し終わった写真は、選択からも外れる
  const picked = selected.filter((id) => ids.includes(id))

  const restore = useMutation({
    mutationFn: (itemIds: number[]) => api.vaultRestore(token, itemIds),
    onSuccess: () => {
      setSelected([])
      void queryClient.invalidateQueries({ queryKey: ['scanStatus'] })
    },
    onError: (err) => toast.error(plainError(err), '戻せませんでした'),
  })
  const busy = jobRunning || restore.isPending

  return (
    <PhotoSourceContext value={source}>
      {changing && (
        <ChangePassword
          vm={vm}
          onDone={() => setChanging(false)}
          reason={bySpareKey ? '予備の鍵で開きました。次からのために、パスワードを決め直してください。' : undefined}
        />
      )}
      <div className="vault-head">
        <div>
          <h2 className="section-title">
            開いています{itemsQuery.data ? `（${items.length.toLocaleString()} 枚）` : ''}
          </h2>
          <p className="muted">10 分さわらないか、アプリを閉じると、自動で閉じます。</p>
        </div>
        <div className="row">
          <ViewMenu view={view} />
          <button type="button" className="button secondary" onClick={() => setChanging((v) => !v)}>
            パスワードを変える
          </button>
          <button type="button" className="button" onClick={() => vm.close.mutate()}>
            いま閉じる
          </button>
        </div>
      </div>

      {unreadable > 0 && (
        <p className="vault-error">
          開けないファイルが {unreadable.toLocaleString()} 件あります。消さずに、そのまま残してあります。
        </p>
      )}
      <QueryState
        isLoading={itemsQuery.isPending}
        isError={itemsQuery.isError}
        error={itemsQuery.error}
        isEmpty={false}
        loadingMessage="写真を読み込み中..."
      />
      {itemsQuery.data && items.length === 0 && (
        <article className="card state-card triage-empty">
          <div className="triage-empty-body">
            <p className="section-title">まだ 1 枚も入っていません</p>
            <p className="muted">
              「フォルダ別に整理」で写真を選んで、「鍵付きへしまう」を押すと、ここに入ります。
            </p>
            <Link to="/organize" className="button">
              フォルダ別に整理を開く
            </Link>
          </div>
        </article>
      )}
      {items.length > 0 && (
        <>
          <PhotoGrid
            items={photos.slice(0, shown)}
            view={view}
            selectedIds={picked}
            onSelect={setSelected}
            onPreview={(item) => setViewing(ids.indexOf(item.id))}
            meta={(item) => `${formatDate(item.taken_at ?? item.mtime)} · ${formatFileSize(item.size)}`}
            place={(item) => shortFolder(parentFolder(item.path))}
            disabled={busy}
          />
          {items.length > shown && (
            <button type="button" className="button secondary show-more" onClick={() => setShown((n) => n + STEP)}>
              もっと見る（あと {(items.length - shown).toLocaleString()} 枚）
            </button>
          )}
          <div className="bulk-bar organize-bar" role="region" aria-label="選んだ写真をどうするか">
            <div className="bulk-bar-text" aria-live="polite">
              {picked.length > 0 ? (
                <b>{picked.length.toLocaleString()} 枚を選択中</b>
              ) : (
                <span className="muted">左上の四角で選びます。写真を押すと大きく見られます</span>
              )}
            </div>
            <div className="row">
              <SelectAllButton
                selected={picked.length}
                disabled={busy}
                hint="入っている写真を全部選びます。"
                onSelectAll={() => setSelected(ids)}
                onClear={() => setSelected([])}
              />
              <button
                type="button"
                className="button"
                disabled={busy || picked.length === 0}
                onClick={() => restore.mutate(picked)}
              >
                {restore.isPending && <Spinner size={14} inline />}
                元の場所へ戻す
              </button>
            </div>
          </div>
        </>
      )}
      {viewing !== null && ids.length > 0 && (
        <GroupViewer ids={ids} title="鍵付きフォルダ" startAt={viewing} onClose={() => setViewing(null)} />
      )}
    </PhotoSourceContext>
  )
}
