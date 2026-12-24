import { Spinner } from '../../components/Spinner'
import { lastSegment } from '../../utils/dayGroups'
import type { BulkMoveVM, FindBy } from './useBulkMove'

/** 移したい写真の探し方。すべて / もとのフォルダ名 / AI で似ているもの */
export function FindTabs({ vm }: { vm: BulkMoveVM }) {
  const { findBy, homeWord, wordHomes, wordPhotos, destinationName } = vm
  const word = homeWord.trim()
  const tabs: Array<{ id: FindBy; label: string }> = [
    { id: 'all', label: `すべて ${vm.photos.length.toLocaleString()}` },
    {
      id: 'home',
      label: word
        ? `もとが「${word}」のフォルダ ${wordPhotos.length.toLocaleString()}`
        : 'もとのフォルダ名で探す',
    },
    {
      id: 'similar',
      label: destinationName ? `「${destinationName}」らしい写真（AI）` : '似ている写真（AI）',
    },
  ]
  return (
    <div className="bulk-find">
      <div className="view-mode-group" role="tablist" aria-label="写真の探し方">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={findBy === tab.id}
            className={`view-mode-button ${findBy === tab.id ? 'active' : ''}`}
            onClick={() => vm.setFindBy(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {findBy === 'all' && vm.homeOptions.length > 1 && (
        <label className="bulk-find-line">
          もとのフォルダ
          <select className="input" value={vm.homeNo} onChange={(e) => vm.setHomeNo(e.target.value)}>
            <option value="">すべて</option>
            {vm.homeOptions.map((h) => (
              <option key={h.no} value={h.no}>
                {h.path === '.' ? 'ライブラリ直下' : h.path}（{h.count.toLocaleString()} 枚）
              </option>
            ))}
          </select>
        </label>
      )}

      {findBy === 'home' && (
        <div className="bulk-find-line">
          <label className="bulk-find-line">
            分類する前のフォルダ名に入っている言葉
            <input
              className="input bulk-find-word"
              type="text"
              value={homeWord}
              placeholder="例: 仕事"
              onChange={(e) => vm.setHomeWord(e.target.value)}
            />
          </label>
          <span className="muted bulk-find-names" title={wordHomes.map((h) => h.path).join('\n') || undefined}>
            {wordHomes.length > 0 &&
              `${wordHomes.length} か所: ${[...new Set(wordHomes.map((h) => lastSegment(h.path)))].join('、')}`}
          </span>
        </div>
      )}

      {findBy === 'similar' && <SimilarLine vm={vm} />}
    </div>
  )
}

function SimilarLine({ vm }: { vm: BulkMoveVM }) {
  const { similarQuery, sampleIds } = vm
  const result = similarQuery.data
  return (
    <div className="bulk-find-line">
      <span className="muted">
        {similarQuery.isFetching ? (
          <>
            <Spinner size={12} inline /> 見本に似た写真を探しています...
          </>
        ) : (
          result?.ready &&
          `見本 ${result.sample_count.toLocaleString()} 枚に似ている順です。AIの見立てなので、違う写真も混ざります。`
        )}
      </span>
      {sampleIds.length > 0 && (
        <button
          type="button"
          className="button ghost"
          disabled={similarQuery.isFetching || !vm.hasNewSamples}
          title="いま選んでいる写真も見本に加えて、もう一度探します"
          onClick={() => vm.setFindBy('similar')}
        >
          選んだ写真も見本にして探し直す
        </button>
      )}
    </div>
  )
}
