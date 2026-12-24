import type { FolderGroup, FolderOption } from '../components/FolderSelect'
import type { CrossFolderCandidate } from '../types'

function toOption(folder: CrossFolderCandidate): FolderOption {
  const parts = folder.name.split(/[\\/]/)
  return {
    path: folder.path,
    label: folder.theme_label,
    parent: parts.slice(0, -1).join(' › '),
    count: folder.file_count,
    note: folder.sub_event_count > 0 ? `まとめ済み ${folder.sub_event_count}` : undefined,
  }
}

/** フォルダの一覧を、AI が分けたもの・自分で作ったもの・そのほか に分ける */
export function folderGroups(folders: CrossFolderCandidate[]) {
  const pick = (test: (f: CrossFolderCandidate) => boolean) => folders.filter(test).map(toOption)
  return {
    ai: { title: 'AIで分類したフォルダ', items: pick((f) => f.is_ai_folder !== false) },
    mine: { title: '自分で作ったフォルダ', items: pick((f) => f.is_my_folder === true) },
    other: {
      title: 'まだ分類していないフォルダ',
      items: pick((f) => f.is_ai_folder === false && !f.is_my_folder),
    },
  } satisfies Record<string, FolderGroup>
}
