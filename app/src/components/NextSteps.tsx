import { Link } from 'react-router-dom'
import { useCleanupSummary } from '../hooks/useCleanupQueries'
import { NAV_ICON_MAP, type NavIconName } from './navIcons'

type Step = {
  to: string
  icon: NavIconName
  title: string
  note: string
  /** undefined は、まだ数えている途中 */
  count: number | undefined
  unit: string
  failed: boolean
  action: string
}

/** ホームの「次にやること」。片付けるものがある作業だけを、件数つきで並べる */
export function NextSteps() {
  const { duplicates, duplicatesNote, blurry, similar, emptyFolders } = useCleanupSummary()

  const steps: Step[] = [
    {
      to: '/duplicates',
      icon: 'duplicate',
      title: '重複した写真',
      note: duplicatesNote,
      count: duplicates.data?.groups.length,
      unit: '組',
      failed: duplicates.isError,
      action: '片付ける',
    },
    {
      to: '/blurry',
      icon: 'blur',
      title: 'ピンボケ候補',
      note: 'ぼやけているかもしれない写真です',
      count: blurry.data?.available,
      unit: '枚',
      failed: blurry.isError,
      action: '確かめる',
    },
    {
      to: '/similar',
      icon: 'similar',
      title: '似た写真',
      note: '連写など、見た目がよく似た写真です',
      count: similar.data?.groups.length,
      unit: '組',
      failed: similar.isError,
      action: '片付ける',
    },
    {
      to: '/empty-folders',
      icon: 'folderEmpty',
      title: '空フォルダ',
      note: '中に何も入っていないフォルダです',
      count: emptyFolders.data?.total,
      unit: '個',
      failed: emptyFolders.isError,
      action: '確かめる',
    },
  ]
  const visible = steps.filter((step) => step.count !== 0)

  return (
    <section aria-label="次にやること">
      <h3 className="section-title next-steps-title">次にやること</h3>
      {visible.length === 0 ? (
        <article className="card state-card">
          <p className="state-text">片付けるものはありません。</p>
        </article>
      ) : (
        <ul className="next-steps">
          {visible.map((step) => {
            const Icon = NAV_ICON_MAP[step.icon]
            return (
              <li key={step.to}>
                <Link to={step.to} className="next-step">
                  <Icon size={20} />
                  <span className="next-step-text">
                    <b>{step.title}</b>
                    <small>{step.note}</small>
                  </span>
                  <span className="next-step-count">
                    {step.count !== undefined ? (
                      <>
                        <b>{step.count.toLocaleString()}</b> {step.unit}
                      </>
                    ) : step.failed ? (
                      '数えられませんでした'
                    ) : (
                      '数えています...'
                    )}
                  </span>
                  <span className="button secondary next-step-action">{step.action}</span>
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
