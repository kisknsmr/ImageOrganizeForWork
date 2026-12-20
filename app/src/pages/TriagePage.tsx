import { FolderDropPanel } from '../components/FolderDropPanel'
import { useTriage } from './triage/useTriage'
import { TriageStage } from './triage/TriageStage'
import { TriageFilmstrip } from './triage/TriageFilmstrip'
import { TriageKeybar } from './triage/TriageKeybar'
import { TriageFoot } from './triage/TriageFoot'

export function TriagePage() {
  const vm = useTriage()
  const { showFolderPanel, current, folders, handleDropToFolder, handleFolderCreated, busy } = vm

  return (
    <section className="page wide triage-page">
      <div className={showFolderPanel ? 'triage-layout' : 'triage-single'}>
        <div className="triage-main">
          <TriageStage vm={vm} />

          <TriageFilmstrip vm={vm} />

          <TriageKeybar vm={vm} />

          <TriageFoot vm={vm} />
        </div>

        {showFolderPanel && (
          <FolderDropPanel
            folders={folders.data?.folders ?? []}
            libraryRoot={folders.data?.root_path}
            counts={folders.data?.counts}
            onDropFiles={handleDropToFolder}
            onFolderCreated={handleFolderCreated}
            rootPath={
              current?.path
                ? current.path.substring(
                    0,
                    current.path.lastIndexOf(current.path.includes('\\') ? '\\' : '/'),
                  )
                : undefined
            }
            disabled={busy}
          />
        )}
      </div>
    </section>
  )
}
