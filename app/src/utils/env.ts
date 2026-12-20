/** Tauri（デスクトップアプリ）の中で動いているか。ブラウザで開いた開発画面では false */
export const isTauri = typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window
