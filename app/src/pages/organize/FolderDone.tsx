import type { BrowsePhotos } from '../../types'
import type { OrganizeVM } from './useOrganize'

/** 絞り込みに合う写真が無くなったとき。決めた枚数と、次にすることを出す */
export function FolderDone({ vm, counts, onAgain }: {
  vm: OrganizeVM
  counts: BrowsePhotos['counts']
  /** 「1 枚ずつ」で、決めずに飛ばした写真をもう一度見る */
  onAgain?: () => void
}) {
  const { upNext, search, filter } = vm
  const finished = counts.none === 0 && counts.all > 0
  const photos = search ? `「${search}」に合う写真` : `「${vm.folderName}」の写真`
  const title =
    search && counts.all === 0
      ? `${photos}はありません`
      : finished
        ? `${photos}は、全部決めました`
        : onAgain
          ? `${photos}のうち、まだ決めていないものが ${counts.none.toLocaleString()} 枚あります`
          : 'ここに入る写真は、まだありません'
  return (
    <article className="card state-card triage-empty">
      <div className="triage-empty-body">
        <p className="section-title">{title}</p>
        {counts.all > 0 && (
          <p className="muted">
            残す {counts.keep.toLocaleString()} 枚・捨てる {counts.discard.toLocaleString()} 枚・あとで{' '}
            {counts.skip.toLocaleString()} 枚
          </p>
        )}
        <div className="row folder-done-actions">
          {onAgain && counts.none > 0 && (
            <button type="button" className="button" onClick={onAgain}>
              残りの {counts.none.toLocaleString()} 枚を見る
            </button>
          )}
          {counts.discard > 0 && filter !== 'discard' && (
            <button
              type="button"
              className="button secondary"
              onClick={() => {
                vm.setFilter('discard')
                vm.setView('list')
              }}
            >
              「捨てる」{counts.discard.toLocaleString()} 枚を確かめる
            </button>
          )}
          {search && (
            <button type="button" className="button secondary" onClick={() => vm.setSearchText('')}>
              検索をやめる
            </button>
          )}
          {finished && !search && upNext && (
            <button
              type="button"
              className="button"
              onClick={() => {
                vm.setFilter('none')
                vm.setFolder(upNext.path)
              }}
            >
              次のフォルダへ: {upNext.label}（{upNext.own.remaining.toLocaleString()} 枚）
            </button>
          )}
        </div>
      </div>
    </article>
  )
}
