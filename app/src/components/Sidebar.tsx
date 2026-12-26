import { useQuery } from '@tanstack/react-query'
import { Link, useLocation } from 'react-router-dom'
import { api } from '../api/client'
import { useVaultStatus } from '../pages/vault/useVault'
import { NAV_ICON_MAP, type NavIconName } from './navIcons'

type NavItem = {
  to: string
  icon: NavIconName
  label: string
  title: string
  /** この入口の中にある、ほかの画面 */
  also?: string[]
}

/** 機能ごとにまとめる。見出しは、その機能の名前にする */
const SECTIONS: Array<{ title: string | null; items: NavItem[] }> = [
  {
    title: null,
    items: [{ to: '/import', icon: 'home', label: 'ホーム', title: '対象フォルダを選んで、写真を取り込みます' }],
  },
  {
    title: 'AI 自動分類',
    items: [
      {
        to: '/ai-organize',
        icon: 'ai',
        label: '分類する',
        title: 'AI が写真の内容を見てフォルダに分けます。イベントごと・日時ごとのまとめもここです',
      },
      {
        to: '/ai-review',
        icon: 'folderCheck',
        label: '分類を確認する',
        title: 'AI が分けたフォルダの中を見て、間違いだけを元に戻す・別のフォルダへ移します',
      },
    ],
  },
  {
    title: 'AI 人物振り分け',
    items: [
      {
        to: '/people',
        icon: 'person',
        label: '人物（顔認識）',
        title: '写真の顔を AI が人ごとにまとめ、人別のフォルダを作ります',
      },
    ],
  },
  {
    title: '自分で整理',
    items: [
      {
        to: '/organize',
        icon: 'gallery',
        label: 'フォルダ別に整理',
        title: 'フォルダを選んで、中の写真を見ながら、残す・捨てる・移すを決めます',
      },
      {
        to: '/bulk-move',
        icon: 'folderMove',
        label: 'まとめて移す',
        title: '違うフォルダに入った写真を、日ごとに選んで別のフォルダへ一気に移します',
      },
      {
        to: '/vault',
        icon: 'lock',
        label: '鍵付きフォルダ',
        title: '見せたくない写真を暗号化してしまい、パスワードで開きます',
      },
    ],
  },
  {
    title: '掃除',
    items: [
      {
        to: '/cleanup',
        icon: 'cleanup',
        label: '掃除・品質',
        title: '重複・似た写真・ピンボケ・低容量の写真を片付けます',
        also: ['/similar', '/duplicates', '/blurry', '/tiny', '/manual'],
      },
      {
        to: '/empty-folders',
        icon: 'folderEmpty',
        label: '空フォルダを削除',
        title: '対象フォルダの中で、何も入っていないフォルダを見つけて、まとめて削除します',
      },
      { to: '/trash', icon: 'trash', label: 'ゴミ箱', title: '捨てた写真を見る・元に戻す・完全に消す' },
    ],
  },
  {
    title: '道具（単独で使う）',
    items: [
      {
        to: '/preprocess',
        icon: 'import',
        label: '種類別に分ける',
        title: '選んだフォルダのファイルを、画像・動画・その他に分けます（対象フォルダとは関係ありません）',
      },
    ],
  },
]

const SETTINGS: NavItem = {
  to: '/settings',
  icon: 'settings',
  label: '設定',
  title: 'ゴミ箱フォルダ・しきい値・ライブラリの設定',
}

/**
 * 左のメニュー。1280×720 の画面でも、スクロールなしで全部見えるようにしている。
 */
export function Sidebar() {
  const { pathname } = useLocation()
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats, refetchInterval: 5000 })
  const trashed = stats.data?.trashed ?? 0
  const vaultOpen = useVaultStatus(10_000).data?.state === 'open'

  const link = (item: NavItem) => {
    const Icon = NAV_ICON_MAP[item.icon]
    const active = pathname === item.to || item.also?.includes(pathname)
    return (
      <Link
        key={item.to}
        to={item.to}
        className={`nav-link ${active ? 'active' : ''}`}
        aria-current={active ? 'page' : undefined}
        title={item.title}
      >
        <span className="nav-link-icon" aria-hidden="true">
          <Icon size={17} />
        </span>
        <span className="nav-link-label">{item.label}</span>
        {item.to === '/vault' && vaultOpen && (
          <span className="nav-link-badge" title="鍵付きフォルダを開いています">
            開
          </span>
        )}
        {item.to === '/trash' && trashed > 0 && (
          <span className="nav-link-badge danger">{trashed.toLocaleString()}</span>
        )}
      </Link>
    )
  }

  return (
    <aside className="sidebar" aria-label="メインメニュー">
      <div className="sidebar-scroll">
        {SECTIONS.map(({ title, items }) => (
          <div key={items[0].to} className="nav-section">
            {title && <p className="nav-title">{title}</p>}
            <nav className="nav-stack" aria-label={title ?? 'ホーム'}>
              {items.map(link)}
            </nav>
          </div>
        ))}
      </div>
      <footer className="sidebar-foot">{link(SETTINGS)}</footer>
    </aside>
  )
}
