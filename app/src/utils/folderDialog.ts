import { isTauri } from './env'

/**
 * Windows エクスプローラーの「パスのコピー」で付く両端の引用符や余計な空白を取り除く。
 */
export function cleanFolderPath(raw: string): string {
  return raw.trim().replace(/^["']+/, '').replace(/["']+$/, '').trim()
}

/**
 * フォルダ選択ダイアログを開き、選ばれたフォルダのパスを返す（Tauri 外・キャンセル時は null）。
 * defaultPath を渡すと、現在入力されているフォルダから開くため選び直ししやすい。
 */
export async function pickFolderDialog(defaultPath?: string): Promise<string | null> {
  if (!isTauri) return null
  const { open } = await import('@tauri-apps/plugin-dialog')
  const cleaned = defaultPath ? cleanFolderPath(defaultPath) : ''
  const selected = await open({
    directory: true,
    multiple: false,
    ...(cleaned ? { defaultPath: cleaned } : {}),
  })
  return typeof selected === 'string' ? selected : null
}
