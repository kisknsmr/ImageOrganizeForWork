export const MIN_PASSWORD = 8

/** 2 回入れたパスワードの、足りない点。よければ null */
export function passwordProblem(password: string, again: string): string | null {
  if (password.length < MIN_PASSWORD) return `パスワードは ${MIN_PASSWORD} 文字以上にしてください`
  if (password !== again) return '2 回のパスワードが違います'
  return null
}
