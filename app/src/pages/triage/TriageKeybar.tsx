import type { TriageVM } from './useTriage'

export function TriageKeybar({ vm }: { vm: TriageVM }) {
  const { hitKey, current, apply, busy } = vm
  return (
    <>
      {current && (
        <div className="keybar" role="group" aria-label="判定キー">
          <button
            type="button"
            className={`key-pad key-discard ${hitKey === 'discard' ? 'hit' : ''}`}
            onClick={() => void apply('discard')}
            disabled={busy}
          >
            <span className="key-cap">A</span>
            <span>DISCARD</span>
            <small>捨てる候補 · ← キー</small>
          </button>
          <button
            type="button"
            className={`key-pad key-skip ${hitKey === 'skip' ? 'hit' : ''}`}
            onClick={() => void apply('skip')}
            disabled={busy}
          >
            <span className="key-cap">S</span>
            <span>SKIP</span>
            <small>あとで · ↓ キー</small>
          </button>
          <button
            type="button"
            className={`key-pad key-keep ${hitKey === 'keep' ? 'hit' : ''}`}
            onClick={() => void apply('keep')}
            disabled={busy}
          >
            <span className="key-cap">D</span>
            <span>KEEP</span>
            <small>残す · → キー</small>
          </button>
        </div>
      )}
    </>
  )
}
