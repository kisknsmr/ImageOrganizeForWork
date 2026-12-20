import type { CrossCompanionMode } from '../../types'
import { Spinner } from '../Spinner'
import type { CrossEventVM } from './useCrossEvent'

export function ParamsStep({ vm }: { vm: CrossEventVM }) {
  const {
    gapHours,
    setGapHours,
    windowHours,
    setWindowHours,
    maxDistanceKm,
    setMaxDistanceKm,
    minAnchorCount,
    setMinAnchorCount,
    pullFromAiFolders,
    setPullFromAiFolders,
    includeVideos,
    setIncludeVideos,
    companionMode,
    setCompanionMode,
    setCheckedEvents,
    activeFolder,
    startGeocode,
    applyMutation,
    events,
    uncachedGps,
    selectedEvents,
    selectedAnchorCount,
    selectedCompanionCount,
    runApply,
    busy,
  } = vm
  return (
    <>
      {activeFolder.trim().length > 0 && (
        <div className="card ai-controls-card">
          <div className="ai-controls-row">
            <label className="ai-control-item" title="この時間以上空くと別の回のイベントとして分けます">
              <span>同イベント間隔</span>
              <select
                className="input ai-mini-select"
                value={gapHours}
                onChange={(e) => setGapHours(Number(e.target.value))}
              >
                <option value={2}>2 時間</option>
                <option value={4}>4 時間（標準）</option>
                <option value={6}>6 時間</option>
                <option value={12}>12 時間</option>
              </select>
            </label>

            <label
              className="ai-control-item"
              title="イベントの開始前・終了後に何時間まで他フォルダの関連写真を引き寄せるか"
            >
              <span>前後引き寄せ幅</span>
              <select
                className="input ai-mini-select"
                value={windowHours}
                onChange={(e) => setWindowHours(Number(e.target.value))}
              >
                <option value={0}>引き寄せなし（本体のみ）</option>
                <option value={1}>前後 ±1 時間</option>
                <option value={2}>前後 ±2 時間（標準）</option>
                <option value={4}>前後 ±4 時間</option>
                <option value={6}>前後 ±6 時間</option>
              </select>
            </label>

            <label
              className="ai-control-item"
              title="両方に GPS がある場合、この距離以内の写真だけを引き寄せます（自宅等の誤混入を防止）"
            >
              <span>GPS 距離上限</span>
              <select
                className="input ai-mini-select"
                value={maxDistanceKm}
                onChange={(e) => setMaxDistanceKm(Number(e.target.value))}
              >
                <option value={2}>2 km 以内</option>
                <option value={5}>5 km 以内（標準）</option>
                <option value={15}>15 km 以内</option>
                <option value={50}>50 km 以内</option>
              </select>
            </label>

            <label className="ai-control-item">
              <span>最小本体枚数</span>
              <select
                className="input ai-mini-select"
                value={minAnchorCount}
                onChange={(e) => setMinAnchorCount(Number(e.target.value))}
              >
                <option value={1}>1 枚〜</option>
                <option value={2}>2 枚〜（標準）</option>
                <option value={3}>3 枚〜</option>
                <option value={5}>5 枚〜</option>
              </select>
            </label>

            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={pullFromAiFolders}
                onChange={(e) => setPullFromAiFolders(e.target.checked)}
              />
              <span>他 _AI_ フォルダ（食事・人物等）からも引き寄せ</span>
            </label>

            <label className="ai-check-item">
              <input
                type="checkbox"
                checked={includeVideos}
                disabled={busy}
                onChange={(e) => setIncludeVideos(e.target.checked)}
              />
              <span>動画も含める</span>
            </label>

            {uncachedGps.length > 0 && (
              <button
                type="button"
                className="button secondary"
                disabled={busy}
                onClick={() => startGeocode.mutate(uncachedGps)}
                title="無料 OpenStreetMap で GPS 座標からゴルフ場名や市町村名を取得します（1度取得するとローカルに永続保存されます）"
              >
                {startGeocode.isPending ? <Spinner size={14} inline /> : null}
                GPS から場所名を自動取得（{uncachedGps.length} 地点）
              </button>
            )}
          </div>

          <div className="ai-dest-row">
            <label className="ai-dest-label">
              作成先: {activeFolder}\&lt;イベント名&gt;\（本体は移動・引き寄せ写真は下の方式で合流）
            </label>
            <div className="row" style={{ flex: 1 }}>
              <select
                className="input ai-mode-select"
                value={companionMode}
                disabled={busy}
                onChange={(e) => setCompanionMode(e.target.value as CrossCompanionMode)}
                aria-label="引き寄せ写真の合流方式"
              >
                <option value="hardlink">引き寄せ: ハードリンク（元フォルダにも残す・容量0）</option>
                <option value="move">引き寄せ: 移動（元フォルダから移す）</option>
                <option value="copy">引き寄せ: コピー（元フォルダにも残す）</option>
              </select>
              <button
                type="button"
                className="button secondary"
                disabled={busy || events.length === 0}
                onClick={() =>
                  setCheckedEvents(Object.fromEntries(events.map((ev) => [ev.id, true])))
                }
              >
                すべて選択
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={busy || events.length === 0}
                onClick={() => setCheckedEvents({})}
              >
                解除
              </button>
              <button
                type="button"
                className="button"
                disabled={busy || selectedEvents.length === 0}
                onClick={() => runApply(selectedEvents)}
              >
                {applyMutation.isPending ? <Spinner size={14} inline /> : null}
                チェックした {selectedEvents.length} イベントをまとめる（本体{' '}
                {selectedAnchorCount.toLocaleString()}
                {selectedCompanionCount > 0
                  ? ` ＋ 引き寄せ ${selectedCompanionCount.toLocaleString()}`
                  : ''}{' '}
                枚）
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
