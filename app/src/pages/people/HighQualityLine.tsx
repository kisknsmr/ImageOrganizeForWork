import type { PeopleVM } from './usePeople'

/** 高精度モードの入り切り。初めて使うときは、何にどれだけかかるかを先に伝える */
export function HighQualityLine({ vm }: { vm: PeopleVM }) {
  const { highQuality, highQualityMutation, startScan, busy } = vm
  if (!highQuality) return null
  const { enabled, active, pending_files: pending } = highQuality

  if (active) {
    return (
      <div className="hq-line">
        <span className="status-chip" title="OpenCV SFace と AuraFace の、2 つの顔 AI で見分けています">
          <span className="status-dot" />
          高精度モード：使用中
        </span>
        <button
          type="button"
          className="button ghost"
          disabled={busy}
          title="1 つの顔 AI だけで見分ける方法に戻し、組み直します。名前を付けた人は残ります"
          onClick={() => highQualityMutation.mutate(false)}
        >
          切る
        </button>
      </div>
    )
  }
  return (
    <div className="hq-line">
      <span>
        <b>高精度モード</b>
        <span className="muted">
          {enabled
            ? `：あと ${pending.toLocaleString()} 枚の読み直しが残っています。終わると使えます。`
            : `：2 つ目の顔 AI も使い、別の人が混ざるのを減らします。初回だけ、AI の取得（約 260MB）と、顔のある写真 ${pending.toLocaleString()} 枚の読み直しをします。途中で止めても続きからできます。`}
        </span>
      </span>
      <button
        type="button"
        className="button secondary"
        disabled={busy}
        onClick={() => (enabled ? startScan.mutate() : highQualityMutation.mutate(true))}
      >
        {enabled ? '続きを読み直す' : '高精度モードを使う'}
      </button>
    </div>
  )
}
