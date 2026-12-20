import { isTauri } from './env'

/** フォルダ選択ダイアログを開き、選ばれたフォルダのパスを返す（Tauri 外・キャンセル時は null） */
export async function pickFolderDialog(): Promise<string | null> {
  if (!isTauri) return null
  const { open } = await import('@tauri-apps/plugin-dialog')
  const selected = await open({ directory: true, multiple: false })
  return typeof selected === 'string' ? selected : null
}
