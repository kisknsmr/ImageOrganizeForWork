/** 分類の厳しさ。テーマとの近さと、もう分けたフォルダに入れてよい見込みの、下限を決める */
export const STRICTNESS = {
  loose: { minScore: 0.19, minConfidence: 0.7 },
  normal: { minScore: 0.22, minConfidence: 0.8 },
  strict: { minScore: 0.26, minConfidence: 0.9 },
} as const

export type Strictness = keyof typeof STRICTNESS

export const STRICTNESS_CHOICES: { value: Strictness; label: string }[] = [
  { value: 'loose', label: '広めに拾う' },
  { value: 'normal', label: 'ふつう' },
  { value: 'strict', label: '確実なものだけ' },
]

/** 1 組に入る枚数のめやす。小さいほど細かく分かれる */
export const DETAIL_CHOICES = [
  { value: 60, label: 'ざっくり（大きなまとまり）' },
  { value: 30, label: 'ふつう' },
  { value: 12, label: '細かく（小さなまとまり）' },
]
