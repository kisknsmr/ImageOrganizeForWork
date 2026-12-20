import { useCallback, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  TriageHistoryContext,
  type TriageHistoryContextValue,
  type TriageHistoryEntry,
} from './triageHistoryStore'

export function TriageHistoryProvider({ children }: { children: ReactNode }) {
  const [history, setHistory] = useState<TriageHistoryEntry[]>([])
  const [judgeTimestamps, setJudgeTimestamps] = useState<number[]>([])
  const undoHandlerRef = useRef<(() => void) | null>(null)

  const pushHistory = useCallback((entry: Omit<TriageHistoryEntry, 'at'>) => {
    const now = Date.now()
    setHistory((prev) => [{ ...entry, at: now }, ...prev].slice(0, 12))
    setJudgeTimestamps((prev) => [...prev.filter((t) => now - t < 15 * 60 * 1000), now])
  }, [])

  const popHistory = useCallback(() => {
    let popped: TriageHistoryEntry | undefined
    setHistory((prev) => {
      popped = prev[0]
      return prev.slice(1)
    })
    return popped
  }, [])

  const registerUndoHandler = useCallback((handler: (() => void) | null) => {
    undoHandlerRef.current = handler
  }, [])

  const triggerUndo = useCallback(() => {
    undoHandlerRef.current?.()
  }, [])

  const pacePerHour = useMemo(() => {
    if (judgeTimestamps.length < 2) return 0
    const spanMs = Math.max(10_000, judgeTimestamps[judgeTimestamps.length - 1] - judgeTimestamps[0])
    return Math.round((judgeTimestamps.length / spanMs) * 3_600_000)
  }, [judgeTimestamps])

  const value = useMemo<TriageHistoryContextValue>(
    () => ({
      history,
      pacePerHour,
      pushHistory,
      popHistory,
      registerUndoHandler,
      triggerUndo,
    }),
    [history, pacePerHour, pushHistory, popHistory, registerUndoHandler, triggerUndo],
  )

  return <TriageHistoryContext.Provider value={value}>{children}</TriageHistoryContext.Provider>
}
