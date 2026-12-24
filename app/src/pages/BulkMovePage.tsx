import { CardListBar } from '../components/CardListBar'
import { QueryState } from '../components/QueryState'
import { RecentMoves } from '../components/RecentMoves'
import { useRangeSelect } from '../hooks/useRangeSelect'
import { useViewMode } from '../hooks/useViewMode'
import { DayCard } from './bulk-move/DayCard'
import { FindTabs } from './bulk-move/FindTabs'
import { MoveBar } from './bulk-move/MoveBar'
import { MoveTargets } from './bulk-move/MoveTargets'
import { DAY_STEP, useBulkMove, type BulkMoveVM } from './bulk-move/useBulkMove'

/** 一覧が空のとき、次に何をすればよいか */
function emptyText(vm: BulkMoveVM): string {
  if (vm.photos.length === 0) return 'このフォルダには写真がありません。'
  if (vm.findBy === 'home') {
    return vm.homeWord.trim()
      ? `もとのフォルダ名に「${vm.homeWord.trim()}」が入っている写真はありません。言葉を変えてみてください。`
      : '探す言葉を入れてください。'
  }
  const similar = vm.similarQuery.data
  if (!similar || similar.ready) return '似ている写真は見つかりませんでした。'
  if (similar.sample_count >= similar.min_samples) return 'このフォルダの写真は、全部が見本になっています。'
  if (vm.sampleIds.length >= similar.min_samples) {
    return '見本の写真を、AIがまだ調べていません。先に「自動分類（AI）」で解析してください。'
  }
  return `見本が足りません（いま ${similar.sample_count} 枚、${similar.min_samples} 枚以上必要）。「すべて」で移したい写真を選んでから、もう一度ここを押してください。`
}

/** まとめて移す。AI が入れ間違えた写真を、日ごとに選んで別のフォルダへ一気に移す */
export function BulkMovePage() {
  const vm = useBulkMove()
  const view = useViewMode('bulk-move')
  const range = useRangeSelect(vm.dayOrder, vm.pickedDays, vm.pickDays)
  const loading = vm.photosQuery.isPending || (vm.findBy === 'similar' && vm.similarQuery.isPending)
  const failed = vm.findBy === 'similar' && vm.similarQuery.isError ? vm.similarQuery : vm.photosQuery

  return (
    <section className="page wide bulk-page">
      <header className="page-header">
        <h2>まとめて移す</h2>
        <p className="page-subtitle">
          違うフォルダに入った写真を、日ごとに選んで一気に移します。あとから元に戻せます。
        </p>
      </header>

      <QueryState
        isLoading={vm.foldersQuery.isPending}
        isError={vm.foldersQuery.isError}
        error={vm.foldersQuery.error}
        isEmpty={false}
        loadingMessage="フォルダを読み込み中..."
      />

      {vm.foldersQuery.data && <MoveTargets vm={vm} />}

      {vm.source === '' ? (
        <article className="card state-card">
          <p className="state-text">「どこから」で、写真を移す元のフォルダを選んでください。</p>
        </article>
      ) : (
        <>
          {vm.photos.length > 0 && <FindTabs vm={vm} />}
          <QueryState
            isLoading={loading}
            isError={failed.isError}
            error={failed.error}
            isEmpty={vm.days.length === 0}
            loadingMessage="写真を読み込み中..."
            emptyMessage={emptyText(vm)}
          />
          {vm.days.length > 0 && (
            <>
              <CardListBar view={view}>
                {vm.days.length.toLocaleString()} 日・{vm.listed.length.toLocaleString()} 枚
              </CardListBar>
              <div className={view.mode === 'grid' ? 'list-grid' : 'card-rows'}>
                {vm.days.slice(0, vm.shownDays).map((group) => (
                  <DayCard
                    key={group.key}
                    day={group.day}
                    photos={group.photos}
                    ids={group.ids}
                    dayTotal={vm.dayTotals.get(group.key) ?? group.ids.length}
                    folder={vm.source}
                    homes={vm.homes}
                    selected={vm.selected}
                    selectedCount={group.ids.filter((id) => vm.selected.has(id)).length}
                    slots={view.mode === 'grid' ? 8 : 5}
                    onPickDay={(shift) => range.pick(group.key, shift)}
                    onPickPhotos={(ids) => vm.pickPhotos(group.ids, ids)}
                  />
                ))}
              </div>
              {vm.days.length > vm.shownDays && (
                <button
                  type="button"
                  className="button secondary show-more"
                  onClick={() => vm.setShownDays((n) => n + DAY_STEP)}
                >
                  もっと見る（あと {(vm.days.length - vm.shownDays).toLocaleString()} 日）
                </button>
              )}
            </>
          )}
        </>
      )}

      <RecentMoves
        batches={vm.recentBatches}
        disabled={vm.busy}
        onUndo={(batchId) => vm.undo.mutate(batchId)}
        onOpen={vm.openInExplorer}
      />

      {vm.source !== '' && <MoveBar vm={vm} />}
    </section>
  )
}
