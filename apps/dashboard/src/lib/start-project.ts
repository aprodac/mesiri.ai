import * as React from 'react'
import { useLocation } from 'react-router-dom'
import { useAuth } from '@/lib/AuthContext'
import { useAllowedScopes, useScope } from '@/lib/ScopeContext'
import { useScopeTree } from '@/lib/scope-look'
import { readStartProject, saveStartProject } from '@/lib/scope-recent'
import { useStartMode } from '@/lib/start-mode'

// UX-109: is "Which project do you mostly work on?" (SCP-05) still to be asked? One answer for the dialog that asks it
// and for the guided tour, which waits for it, so a first login is one question at a time: how to start, which project,
// then the tour.

const answered = new Set<string>()
const listeners = new Set<() => void>()
const subscribe = (fn: () => void) => {
  listeners.add(fn)
  return () => void listeners.delete(fn)
}

export function answerStartProject(userId: string | undefined, projectId: string | 'skip') {
  if (!userId) return
  saveStartProject(userId, projectId)
  answered.add(userId)
  listeners.forEach((fn) => fn())
}

/** `ask`: show the question now. `pending`: it is showing, or not known yet. */
export function useStartProjectQuestion(): { ask: boolean; pending: boolean } {
  const { me } = useAuth()
  const allowed = useAllowedScopes()
  const { arrivedFrom } = useScope()
  const { pathname } = useLocation()
  const { tree, loading } = useScopeTree()
  const start = useStartMode()
  const userId = me?.user_id
  const never = React.useSyncExternalStore(subscribe, () => !!userId && !answered.has(userId) && readStartProject(userId) === null)
  const may = never && allowed.includes('project') && !allowed.includes('portfolio') && !arrivedFrom && pathname !== '/welcome'
  // "How would you like to start?" (StartQuestionDialog) goes first.
  const ask = may && !loading && tree.length > 1 && start.ready && !start.ask
  return { ask, pending: ask || (may && loading) }
}
