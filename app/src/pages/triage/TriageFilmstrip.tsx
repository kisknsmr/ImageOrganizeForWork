import { api } from '../../api/client'
import type { TriageVM } from './useTriage'

export function TriageFilmstrip({ vm }: { vm: TriageVM }) {
  const { setLastId, setZoomed, upcomingItems } = vm
  return (
    <>
      {upcomingItems.length > 0 && (
        <div className="film-wrap">
          <div className="film-label">
            <span>次の写真 — フィルムストリップ</span>
            <span>クリックで先頭へ移動 · 次の {Math.min(3, upcomingItems.length)} 枚を先読み中</span>
          </div>
          <div className="film">
            <div className="film-frames">
              {upcomingItems.map((item, idx) => (
                <button
                  key={item.id}
                  type="button"
                  className={`film-frame ${idx === 0 ? 'next' : ''}`}
                  title={`${item.filename} を今すぐ表示`}
                  onClick={() => {
                    setZoomed(false)
                    setLastId(Math.max(0, item.id - 1))
                  }}
                >
                  <img src={api.thumbnailUrl(item.id)} alt={item.filename} loading="lazy" />
                  {idx === 0 && <span className="next-tag">NEXT</span>}
                  <span className="frame-no">#{String(idx + 1).padStart(2, '0')}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </>
  )
}
