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
            <span>捨てる</span>
            <small>← キーでも</small>
          </button>
          <button
            type="button"
            className={`key-pad key-skip ${hitKey === 'skip' ? 'hit' : ''}`}
            onClick={() => void apply('skip')}
            disabled={busy}
          >
            <span className="key-cap">S</span>
            <span>あとで</span>
            <small>↓ キーでも</small>
          </button>
          <button
            type="button"
            className={`key-pad key-keep ${hitKey === 'keep' ? 'hit' : ''}`}
            onClick={() => void apply('keep')}
            disabled={busy}
          >
            <span className="key-cap">D</span>
            <span>残す</span>
            <small>→ キーでも</small>
          </button>
        </div>
      )}
    </>
  )
}
