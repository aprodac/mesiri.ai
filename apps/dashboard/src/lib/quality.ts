import { api } from './api'
import type { BillFile } from './bill-upload'

// QC-01: checks before key work, and concrete cube tests. The shapes mirror backend/src/mesiri/domains/quality
// (router.py describes the routes; logic.py the states). Snags are tasks of a kind: lib/tasks.ts. Plan:
// docs/plans/quality-plan.md.

export type Answer = 'ok' | 'not_ok' | 'na'
export type CheckState = 'open' | 'not_ok' | 'ready' | 'passed'
export type CubeState = 'waiting' | 'due' | 'early_low' | 'passed' | 'low'

interface Where {
  id: string
  project_id: string
  project_name: string
  site_id: string | null
  site_name: string | null
  place_id: string | null
  place_name: string | null
  title: string
  created_by_name: string | null
  created_at: string
  may: { write: boolean; delete: boolean }
}

export interface Check extends Where {
  ref: string
  checklist: string
  state: CheckState
  points: number
  ok: number
  not_ok: number
  left: number
  snags_open: number
  passed_at: string | null
  passed_by_name: string | null
}

export interface CheckPoint {
  n: number
  text: string
  answer: Answer | null
  note: string | null
  by: string | null
  at: string | null
  was_not_ok: boolean
  photo_url: string | null
  photo_is_pdf: boolean
}

export interface CheckDetail extends Check {
  items: CheckPoint[]
  why_not_pass: string | null
}

export interface Cube extends Where {
  grade: number
  cast_on: string
  strength_7: string | null
  strength_28: string | null
  report_7_url: string | null
  report_28_url: string | null
  state: CubeState
  due_age: 7 | 28 | null
  due_on: string | null
}

export interface QualityOptions {
  sites: { id: string; name: string }[]
  places: { id: string; label: string; site_id: string | null }[]
  checklists: { key: string; title: string; points: string[] }[]
  may_write: boolean
}

const at = (projectId?: string | null, siteId?: string | null) => ({ params: { project_id: projectId || undefined, site_id: siteId || undefined } })

export async function fetchQualityOptions(projectId: string): Promise<QualityOptions> {
  return (await api.get<QualityOptions>('/quality/options', at(projectId))).data
}

export async function fetchChecks(projectId?: string | null, siteId?: string | null): Promise<Check[]> {
  return (await api.get<{ items: Check[] }>('/quality/checks', at(projectId, siteId))).data.items
}

export async function fetchCheck(id: string): Promise<CheckDetail> {
  return (await api.get<CheckDetail>(`/quality/checks/${id}`)).data
}

export async function startCheck(body: { project_id: string; checklist: string; title?: string | null; site_id?: string | null; place_id?: string | null; points?: string[] }): Promise<CheckDetail> {
  return (await api.post<CheckDetail>('/quality/checks', body)).data
}

export async function addPoint(id: string, text: string): Promise<CheckDetail> {
  return (await api.post<CheckDetail>(`/quality/checks/${id}/points`, { text })).data
}

/** The note and photo already there stay unless new ones are sent. */
export async function answerPoint(id: string, n: number, body: { answer: Answer | null; note?: string | null; file?: BillFile | null }): Promise<CheckDetail> {
  return (await api.post<CheckDetail>(`/quality/checks/${id}/points/${n}`, body)).data
}

export async function passCheck(id: string): Promise<CheckDetail> {
  return (await api.post<CheckDetail>(`/quality/checks/${id}/pass`)).data
}

export async function deleteCheck(id: string): Promise<void> {
  await api.delete(`/quality/checks/${id}`)
}

export async function fetchCubes(projectId?: string | null, siteId?: string | null): Promise<Cube[]> {
  return (await api.get<{ items: Cube[] }>('/quality/cubes', at(projectId, siteId))).data.items
}

export async function addCube(body: { project_id: string; title: string; grade: number; cast_on: string; site_id?: string | null; place_id?: string | null }): Promise<Cube> {
  return (await api.post<Cube>('/quality/cubes', body)).data
}

export async function setCubeResult(id: string, body: { age: 7 | 28; strength: string | null; file?: BillFile | null }): Promise<Cube> {
  return (await api.post<Cube>(`/quality/cubes/${id}/result`, body)).data
}

export async function deleteCube(id: string): Promise<void> {
  await api.delete(`/quality/cubes/${id}`)
}

const BAD = 'bg-destructive/10 text-destructive'
const GOOD = 'bg-success-soft text-success'
const WARN = 'bg-draft-soft text-draft'
const PLAIN = 'bg-muted text-muted-foreground'

export function checkLook(c: Check): { label: string; chip: string } {
  if (c.state === 'passed') return { label: 'Passed', chip: GOOD }
  if (c.state === 'not_ok') return { label: `${c.not_ok} not OK`, chip: BAD }
  if (c.state === 'ready') return { label: 'Ready to pass', chip: WARN }
  return { label: `${c.left} to check`, chip: PLAIN }
}

export const CUBE_LOOK: Record<CubeState, { label: string; chip: string }> = {
  passed: { label: 'Passed', chip: GOOD },
  low: { label: 'Below grade', chip: BAD },
  due: { label: 'Result due', chip: WARN },
  early_low: { label: 'Low at 7 days', chip: WARN },
  waiting: { label: 'Curing', chip: PLAIN },
}
