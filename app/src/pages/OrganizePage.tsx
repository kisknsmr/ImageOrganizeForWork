import { Link } from 'react-router-dom'
import { QueryState } from '../components/QueryState'
import { FolderNav } from './organize/FolderNav'
import { OneByOne } from './organize/OneByOne'
import { PhotoList } from './organize/PhotoList'
import { useOrganize } from './organize/useOrganize'

/** フォルダ別に整理。左でフォルダを選び、その中の写真だけを見て、残す・捨てるを決める */
export function OrganizePage() {
  const vm = useOrganize()
  const { foldersQuery, current } = vm
  return (
    <section className="page wide organize-page">
      <QueryState
        isLoading={foldersQuery.isPending}
        isError={foldersQuery.isError}
        error={foldersQuery.error}
        isEmpty={false}
        loadingMessage="フォルダを読み込み中..."
      />
      {foldersQuery.data && !current && (
        <article className="card state-card triage-empty">
          <div className="triage-empty-body">
            <p className="section-title">まだ写真を取り込んでいません</p>
            <p className="muted">ホームで対象フォルダを選んで、写真を取り込んでください。</p>
            <Link to="/import" className="button">
              ホームを開く
            </Link>
          </div>
        </article>
      )}
      {current && (
        <div className="organize-layout">
          <FolderNav vm={vm} />
          <div className="organize-main">{vm.view === 'one' ? <OneByOne vm={vm} /> : <PhotoList vm={vm} />}</div>
        </div>
      )}
    </section>
  )
}
