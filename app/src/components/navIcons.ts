import {
  AiIcon,
  BlurIcon,
  CleanupIcon,
  DuplicateIcon,
  FolderCheckIcon,
  FolderMoveIcon,
  GalleryIcon,
  HomeIcon,
  ImportIcon,
  ManualSortIcon,
  PersonIcon,
  ResetIcon,
  SettingsIcon,
  SimilarIcon,
  TinyFileIcon,
  TrashIcon,
} from './icons'

export const NAV_ICON_MAP = {
  home: HomeIcon,
  gallery: GalleryIcon,
  import: ImportIcon,
  duplicate: DuplicateIcon,
  blur: BlurIcon,
  tiny: TinyFileIcon,
  similar: SimilarIcon,
  manual: ManualSortIcon,
  ai: AiIcon,
  folderCheck: FolderCheckIcon,
  folderMove: FolderMoveIcon,
  person: PersonIcon,
  cleanup: CleanupIcon,
  trash: TrashIcon,
  settings: SettingsIcon,
  reset: ResetIcon,
} as const

export type NavIconName = keyof typeof NAV_ICON_MAP
