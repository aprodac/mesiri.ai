import { api } from '@/lib/api'

// CC-14 / DOC-07: the closeout report and the client's handover pack. Backend: domains/costing/closeout.py and
// domains/documents/handover.py.

export interface CloseoutItem {
  key: string
  group: 'site' | 'money'
  label: string
  count: number | null
  amount: string | null
  to: string
}
export interface CloseoutClient {
  contract_value: string | null
  variations_approved: string
  variations_waiting: number
  billed: string
  bills: number
  received: string
  owed: string
  open_bills: number
  retention_left: string
  retention_due_on: string | null
  not_billed: string
}
export interface Closeout {
  date: string
  project: { id: string; name: string; stage: string; stage_label: string; start_date: string | null; planned_finish: string | null }
  budget: { budget: string | null; spent: string; difference: string | null; kinds: { key: string; label: string; budget: string | null; spent: string }[] }
  work: {
    count: number
    finished: number
    over_planned: number
    done_pct: string | null
    lines: { section: string; code: string | null; work: string; unit: string; planned: string; done: string; left: string; percent: string | null; over_planned: boolean; finished: boolean }[]
  }
  materials: { material_id: string; material: string; unit: string; should_have_used: string; received: string; used: string; used_over_work: string | null; on_hand: string }[]
  stock: { total: string; no_rate: number; rows: { material_id: string; material: string; unit: string; on_hand: string; value: string | null }[] }
  suppliers: { total: string; retention_held: string; rows: { vendor_id: string; name: string; balance: string; not_billed: string; overdue: string }[] }
  wages_due: string
  /** Null for a project manager: client bills are for the owner, admin and finance. */
  client: CloseoutClient | null
  left: CloseoutItem[]
}
export interface HandoverPack {
  folders: { key: 'drawing' | 'approval' | 'test_report' | 'handover'; count: number }[]
  files: number
  size_bytes: number
  too_big: boolean
  /** From approved site reports only, at most 20 a room; `more_photos` are left out. */
  photos: number
  rooms: number
  more_photos: number
  checks: number
  checks_passed: number
  cubes: number
  cubes_passed: number
}

export async function fetchCloseout(projectId: string): Promise<Closeout> {
  return (await api.get(`/cost/projects/${projectId}/closeout`)).data
}
export async function fetchHandoverPack(projectId: string): Promise<HandoverPack> {
  return (await api.get(`/projects/${projectId}/handover-pack`)).data
}

const slug = (name: string) => name.replace(/[^A-Za-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'project'

/** The server's words for a refused download: a blob request hides them in the blob. */
async function blobError(err: unknown): Promise<never> {
  const res = (err as { response?: { data?: unknown } })?.response
  if (res?.data instanceof Blob) {
    try {
      res.data = JSON.parse(await res.data.text())
    } catch {
      /* not JSON: keep the error as it is */
    }
  }
  throw err
}

export async function downloadCloseout(c: Closeout, kind: 'pdf' | 'xlsx'): Promise<{ blob: Blob; filename: string }> {
  const res = await api.get(`/cost/projects/${c.project.id}/closeout/${kind}`, { responseType: 'blob' }).catch(blobError)
  return { blob: res.data as Blob, filename: `closeout-${slug(c.project.name)}-${c.date}.${kind}` }
}
export async function downloadHandoverPack(projectId: string, name: string, date: string): Promise<{ blob: Blob; filename: string }> {
  const res = await api.get(`/projects/${projectId}/handover-pack/zip`, { responseType: 'blob', timeout: 0 }).catch(blobError)
  return { blob: res.data as Blob, filename: `handover-${slug(name)}-${date}.zip` }
}
