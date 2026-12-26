import type { CrossCompanionMode, CrossPullSource } from '../../types'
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
    pullSource,
    setPullSource,
    hideNoCompanion,
    setHideNoCompanion,
    includeVideos,
    setIncludeVideos,
    companionMode,
    setCompanionMode,
    setCheckedEvents,
    activeFolder,
    startGeocode,
    applyMutation,
    events,
    visibleEvents,
    hiddenNoCompanionCount,
    uncachedGps,
    selectedEvents,
    selectedAnchorCount,
    selectedCompanionCount,
    runApply,
    busy,
  } = vm

  const withCompanionCount = events.filter((ev) => ev.companion_count > 0).length

  return (
    <>
      {activeFolder.trim().length > 0 && (
        <div className="card ctrl-deck">
          {/* ① 抽出・引き寄せ条件 */}
          <div className="ctrl-section">
            <div className="ctrl-section-head">
              <div className="ctrl-section-title-group">
                <span className="ctrl-step-badge">条件</span>
                <h3 className="ctrl-section-title">イベント検出・引き寄せフィルター</h3>
              </div>
              <div className="ctrl-section-tools">
                {uncachedGps.length > 0 && (
                  <button
                    type="button"
                    className="button secondary"
                    disabled={busy}
                    onClick={() => startGeocode.mutate(uncachedGps)}
                    title="無料 OpenStreetMap で GPS 座標からゴルフ場名や市町村名を取得します（ローカル保存）"
                  >
                    {startGeocode.isPending ? <Spinner size={14} inline /> : null}
                    GPS から場所名を取得（{uncachedGps.length} 地点）
                  </button>
                )}
              </div>
            </div>

            <div className="ctrl-grid cols-5">
              <label className="ctrl-field" title="1日ごと: 同じ日の写真を1つにまとめます。時間: その時間以上空くと別のイベントに分けます">
                <span className="ctrl-field-label">別イベントにする間隔</span>
                <select
                  className="input"
                  value={gapHours}
                  disabled={busy}
                  onChange={(e) => setGapHours(Number(e.target.value))}
                >
                  <option value={24}>1日ごと（標準）</option>
                  <option value={2}>2 時間</option>
                  <option value={4}>4 時間</option>
                  <option value={6}>6 時間</option>
                  <option value={12}>12 時間</option>
                </select>
              </label>

              <label
                className="ctrl-field"
                title="イベントの前後、どこまでの写真を集めるか。1日以上は日付で数えます（±1日なら、前の日と次の日の全部）"
              >
                <span className="ctrl-field-label">関連写真の前後幅</span>
                <select
                  className="input"
                  value={windowHours}
                  disabled={busy}
                  onChange={(e) => setWindowHours(Number(e.target.value))}
                >
                  <option value={0}>イベント中のみ（±0 時間）</option>
                  <option value={1}>前後 ±1 時間</option>
                  <option value={2}>前後 ±2 時間（標準）</option>
                  <option value={4}>前後 ±4 時間</option>
                  <option value={6}>前後 ±6 時間</option>
                  <option value={24}>前後 ±1 日</option>
                  <option value={48}>前後 ±2 日</option>
                  <option value={72}>前後 ±3 日</option>
                </select>
              </label>

              <label
                className="ctrl-field"
                title="両方に GPS がある場合、この距離以内の写真だけを引き寄せます"
              >
                <span className="ctrl-field-label">GPS 距離の上限</span>
                <select
                  className="input"
                  value={maxDistanceKm}
                  disabled={busy}
                  onChange={(e) => setMaxDistanceKm(Number(e.target.value))}
                >
                  <option value={2}>2 km 以内</option>
                  <option value={5}>5 km 以内（標準）</option>
                  <option value={15}>15 km 以内</option>
                  <option value={50}>50 km 以内</option>
                </select>
              </label>

              <label className="ctrl-field" title="この枚数以上あるまとまりだけをイベント候補として表示します">
                <span className="ctrl-field-label">イベント最小枚数</span>
                <select
                  className="input"
                  value={minAnchorCount}
                  disabled={busy}
                  onChange={(e) => setMinAnchorCount(Number(e.target.value))}
                >
                  <option value={1}>1 枚〜</option>
                  <option value={2}>2 枚〜（標準）</option>
                  <option value={3}>3 枚〜</option>
                  <option value={5}>5 枚〜</option>
                </select>
              </label>

              <label
                className="ctrl-field"
                title="同時間帯・近傍から引き寄せる対象範囲（AI 未分類画像を含む／未分類のみ／他カテゴリーのみ）"
              >
                <span className="ctrl-field-label">引き寄せ対象フォルダ</span>
                <select
                  className="input"
                  value={pullSource}
                  disabled={busy}
                  onChange={(e) => setPullSource(e.target.value as CrossPullSource)}
                >
                  <option value="all">未分類 ＋ 他 _AI_ フォルダ（すべて）</option>
                  <option value="unsorted">AI 未分類の画像のみ</option>
                  <option value="ai_only">他 _AI_ フォルダのみ</option>
                </select>
              </label>
            </div>

            <div className="ctrl-toggles" role="group" aria-label="表示フィルター">
              <label
                className={`ctrl-toggle-chip ${hideNoCompanion ? 'active' : ''}`}
                title="他フォルダからの追加（引き寄せ）候補が 0 枚のイベントを一覧から隠します"
              >
                <input
                  type="checkbox"
                  checked={hideNoCompanion}
                  onChange={(e) => setHideNoCompanion(e.target.checked)}
                />
                <span>追加候補がないイベントを非表示</span>
                {events.length > 0 && (
                  <span className="ctrl-toggle-count">
                    候補あり {withCompanionCount}/{events.length}
                    {hiddenNoCompanionCount > 0 ? ` · ${hiddenNoCompanionCount}件非表示` : ''}
                  </span>
                )}
              </label>

              <label
                className={`ctrl-toggle-chip ${includeVideos ? 'active' : ''}`}
                title="ON にすると動画ファイルもイベント検出・引き寄せ対象に含めます"
              >
                <input
                  type="checkbox"
                  checked={includeVideos}
                  disabled={busy}
                  onChange={(e) => setIncludeVideos(e.target.checked)}
                />
                <span>動画も含める</span>
              </label>
            </div>
          </div>

          {/* ② 出力方式・一括実行 */}
          <div className="ctrl-action-bar">
            <div className="ctrl-section-head">
              <div className="ctrl-section-title-group">
                <span className="ctrl-step-badge action">実行</span>
                <h3 className="ctrl-section-title">まとめ方式と一括実行</h3>
              </div>
              <span className="ctrl-dest-hint mono" title={activeFolder}>
                作成先: {activeFolder}\&lt;イベント名&gt;\
              </span>
            </div>

            <div className="ctrl-exec-row">
              <div className="ctrl-exec-left">
                <label className="ctrl-inline-field">
                  <span className="ctrl-field-label">追加写真の扱い</span>
                  <select
                    className="input"
                    value={companionMode}
                    disabled={busy}
                    onChange={(e) => setCompanionMode(e.target.value as CrossCompanionMode)}
                    aria-label="引き寄せ写真の合流方式"
                  >
                    <option value="hardlink">ハードリンク（元にも残す・容量0）</option>
                    <option value="move">移動（元フォルダから移す）</option>
                    <option value="copy">コピー（元にも残す）</option>
                  </select>
                </label>

                <div className="ctrl-select-btns">
                  <button
                    type="button"
                    className="button secondary"
                    disabled={busy || visibleEvents.length === 0}
                    onClick={() =>
                      setCheckedEvents(Object.fromEntries(visibleEvents.map((ev) => [ev.id, true])))
                    }
                  >
                    表示中をすべて選択
                  </button>
                  <button
                    type="button"
                    className="button ghost"
                    disabled={busy || selectedEvents.length === 0}
                    onClick={() => setCheckedEvents({})}
                  >
                    選択解除
                  </button>
                </div>
              </div>

              <button
                type="button"
                className="button btn-fixed-primary"
                disabled={busy || selectedEvents.length === 0}
                onClick={() => runApply(selectedEvents)}
              >
                {applyMutation.isPending ? <Spinner size={14} inline /> : null}
                チェックした {selectedEvents.length} イベントをまとめる（本体{' '}
                {selectedAnchorCount.toLocaleString()}
                {selectedCompanionCount > 0
                  ? ` ＋ 追加 ${selectedCompanionCount.toLocaleString()}`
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
