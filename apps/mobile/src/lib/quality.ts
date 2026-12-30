import { get, post, request } from './api'
import { kept } from './kept'
import type { OutboxItem } from './outbox'

// MOB-36: checks before key work and concrete cube tests (QC-01) on the phone: the dashboard's own routes. An answer
// goes through the outbox, so a slab with no signal can still be checked; passing one is live, never queued.

export type Answer = 'ok' | 'not_ok' | 'na'

interface Where {
  id: string
  title: string
  place_name: string | null
  created_by_name: string | null
  may: { write: boolean; delete: boolean }
}

export interface Check extends Where {
  ref: string
  state: 'open' | 'not_ok' | 'ready' | 'passed'
  points: number
  ok: number
  not_ok: number
  left: number
  snags_open: number
  passed_at: string | null
  passed_by_name: string | null
}

export interface Point {
  n: number
  text: string
  answer: Answer | null
  note: string | null
  by: string | null
  was_not_ok: boolean
  photo_url: string | null
  photo_is_pdf: boolean
  /** Still on this phone. */
  waiting?: boolean
}

export interface CheckDetail extends Check {
  items: Point[]
}

export interface Cube extends Where {
  grade: number
  cast_on: string
  strength_7: string | null
  strength_28: string | null
  state: 'waiting' | 'due' | 'early_low' | 'passed' | 'low'
  due_age: 7 | 28 | null
  due_on: string | null
}

export interface QualityOptions {
  places: { id: string; label: string; site_id: string | null }[]
  checklists: { key: string; title: string; points: string[] }[]
  may_write: boolean
}

export const checksQuery = (projectId: string, siteId: string) => ({ queryKey: ['quality', 'checks', siteId], queryFn: kept(`checks:${siteId}`, async () => (await get<{ items: Check[] }>('/quality/checks', { project_id: projectId, site_id: siteId })).items) })
export const cubesQuery = (projectId: string, siteId: string) => ({ queryKey: ['quality', 'cubes', siteId], queryFn: kept(`cubes:${siteId}`, async () => (await get<{ items: Cube[] }>('/quality/cubes', { project_id: projectId, site_id: siteId })).items) })
export const qualityOptionsQuery = (projectId: string) => ({ queryKey: ['quality-options', projectId], queryFn: kept(`quality-options:${projectId}`, () => get<QualityOptions>('/quality/options', { project_id: projectId })), staleTime: 10 * 60_000 })
/** Its photo links last ten minutes, so it is read again before that. */
export const checkQuery = (id: string) => ({ queryKey: ['quality', 'check', id], queryFn: kept(`check:${id}`, () => get<CheckDetail>(`/quality/checks/${id}`)), refetchInterval: 8 * 60_000 })

export const startCheck = (body: Record<string, unknown>, key: string) => request<CheckDetail>('POST', '/quality/checks', { json: body, headers: { 'Idempotency-Key': key } })
export const passCheck = (id: string) => post<CheckDetail>(`/quality/checks/${id}/pass`)
export const removeCheck = (id: string) => request('DELETE', `/quality/checks/${id}`)
export const answerPath = (id: string, n: number) => `/quality/checks/${id}/points/${n}`

/** The check as the person left it: answers still on the phone laid over the server's. */
export function withWaiting(check: CheckDetail, items: OutboxItem[]): CheckDetail {
  const points = check.items.map((p) => {
    const mine = items.filter((x) => x.path === answerPath(check.id, p.n) && (x.status === 'waiting' || x.status === 'sending'))
    const last = mine[mine.length - 1]?.body as { answer: Answer; note?: string | null } | undefined
    return last ? { ...p, answer: last.answer, note: 'note' in last ? (last.note ?? null) : p.note, waiting: true } : p
  })
  const count = (f: (p: Point) => boolean) => points.filter(f).length
  return { ...check, items: points, ok: count((p) => p.answer === 'ok' || p.answer === 'na'), not_ok: count((p) => p.answer === 'not_ok'), left: count((p) => p.answer === null) }
}
