import { createContext, useContext } from 'react'
import type { FileItem } from '../types'

export type TriageAction = 'keep' | 'discard' | 'skip'

export type TriageHistoryEntry = {
  id: number
  filename: string
  action: TriageAction
  prev: FileItem['triage_status']
  at: number
}

export type TriageHistoryContextValue = {
  history: TriageHistoryEntry[]
  pacePerHour: number
  pushHistory: (entry: Omit<TriageHistoryEntry, 'at'>) => void
  popHistory: () => TriageHistoryEntry | undefined
  registerUndoHandler: (handler: (() => void) | null) => void
  triggerUndo: () => void
}

export const TriageHistoryContext = createContext<TriageHistoryContextValue | null>(null)

export function useTriageHistory(): TriageHistoryContextValue {
  const ctx = useContext(TriageHistoryContext)
  if (!ctx) throw new Error('useTriageHistory must be used within TriageHistoryProvider')
  return ctx
}
