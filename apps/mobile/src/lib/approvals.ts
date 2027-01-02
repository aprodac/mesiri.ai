import { get, picture, post, put, request } from './api'
import { kept } from './kept'
import type { Category } from '../theme'
import type { MaterialRequest } from './mesiri'

// MOB-24: what is waiting for this person (NXT-08, GET /approvals/waiting) and each module's own decision on it. The
// server's list already follows the person's role, projects and sites; a row is there only if they may act on it.
// Decisions are never queued (unlike a form, MOB-07): they move money and stock, so they need the server's answer.

export type WaitingKind = 'site_report' | 'material_request' | 'subcontract_bill' | 'ra_bill' | 'wage_sheet' | 'labour_split' | 'task' | 'stock_count' | 'ai_entry'

export interface WaitingItem {
  kind: WaitingKind
  id: string
  ref: string | null
  title: string
  detail: string | null
  project_id: string | null
  project_name: string | null
  site_id: string | null
  site_name: string | null
  since: string | null
  urgent: boolean
  /** site_report: the site's day. */
  date?: string
  amount?: string | null
  /** ai_entry: my own, sent back to me. */
  mine?: boolean
  /** ai_entry: how many things to look at twice. */
  flags?: number
}

export interface Waiting {
  today: string
  total: number
  urgent: number
  items: WaitingItem[]
  unavailable: WaitingKind[]
}

export const waitingQuery = {
  queryKey: ['approvals'],
  queryFn: kept('approvals', () => get<Waiting>('/approvals/waiting')),
  staleTime: 15_000,
  refetchInterval: 60_000,
}

/** The office roles: Approvals is a tab for them (a site role has Requests there). What they may decide is the API's. */
const OFFICE = ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'PROJECT_MANAGER', 'FINANCE']
export const isOffice = (role?: string | null) => OFFICE.includes((role ?? '').toUpperCase())

export const KIND_CAT: Record<WaitingKind, Category> = {
  site_report: 'work',
  material_request: 'material',
  subcontract_bill: 'money',
  ra_bill: 'money',
  wage_sheet: 'money',
  labour_split: 'people',
  task: 'work',
  stock_count: 'material',
  ai_entry: 'work',
}
export const KIND_ORDER: WaitingKind[] = ['site_report', 'material_request', 'subcontract_bill', 'ra_bill', 'wage_sheet', 'labour_split', 'stock_count', 'ai_entry', 'task']

/** Whole days an item has waited (0 = today). */
export function daysWaited(since: string | null, today: string): number {
  if (!since || !today) return 0
  return Math.max(0, Math.round((Date.parse(today.slice(0, 10)) - Date.parse(since.slice(0, 10))) / 86_400_000))
}

export const num = (v: string | number | null | undefined) => Number(v ?? 0) || 0
export const show = (v: string | number | null | undefined) => String(+num(v).toFixed(2))
/** Rupees as the company writes them: ₹1,25,000. */
/** An amount to read at a glance: ₹4 Cr, ₹1.25 L, ₹45,000. */
export function rupeesShort(v: string | number | null | undefined): string {
  const n = num(v)
  const a = Math.abs(n)
  // By what it rounds to: ₹99,99,999 is ₹1 Cr, never ₹100 L.
  const [by, word] = a >= 9_999_500 ? [10_000_000, ' Cr'] : a >= 100_000 ? [100_000, ' L'] : [1, '']
  return `${n < 0 ? '−' : ''}₹${(a / by).toLocaleString('en-IN', { maximumFractionDigits: by === 1 ? 0 : 2 })}${word}`
}
export const rupees = (v: string | number | null | undefined) => `${num(v) < 0 ? '−' : ''}₹${Math.abs(num(v)).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`

// ── What a decision is made on ──────────────────────────────────────────────

export interface RequestDetail extends Omit<MaterialRequest, 'lines'> {
  project_id: string
  site_id: string
  project_name: string
  lines: {
    id: string
    material_id: string
    unit_id: string
    material: string
    unit: string
    unit_name: string
    quantity: string
    at_site: string
    on_order: string
    to_buy: string
    elsewhere: { site_id: string; site_name: string; quantity: string }[]
    /** Only for the roles that see the company's spending. */
    last_rate: { unit_cost: string; unit: string | null; supplier: string | null } | null
  }[]
  duplicates: { id: string; ref: string; requested_by_name: string | null }[]
  /** An order covers it: it moves with the order, so there is nothing to decide here. */
  follows_order: boolean
  may_decide: boolean
}
/** MOB-34: an order made from a request, each line on its request line, so the asker is told and the request follows it. */
export const placeOrder = (
  key: string,
  body: {
    project_id: string
    site_id: string
    supplier: string
    expected_date: string | null
    confirm_duplicate: boolean
    lines: { material_id: string; unit_id: string; quantity: string; rate: string | null; request_line_id: string }[]
  },
) => request<{ id: string; ref: string }>('POST', '/procurement/orders', { json: body, headers: { 'Idempotency-Key': key } })
export const suppliersQuery = {
  queryKey: ['suppliers'],
  queryFn: async () => (await get<{ id: string; name: string; kind?: string | null; status?: string | null }[]>('/finance/vendors')).filter((v) => v.kind !== 'subcontractor' && (v.status ?? 'active') === 'active'),
  staleTime: 10 * 60_000,
  retry: false as const,
}
export const fetchRequest = (id: string) => get<RequestDetail>(`/procurement/requests/${id}`)

export interface Bill {
  id: string
  ref: string
  wo_ref: string
  bill_date: string
  gross: string
  flags: { words: string }[]
  retention_amount: string
  advance_recovered: string
  tds_amount: string
  net_payable: string | null
  lines: { line_id: string; description: string; unit: string; quantity: string; rate: string; agreed_rate: string; amount: string }[]
}
/** The bill as its module lists it; null once someone has decided it. */
export const fetchBill = async (id: string) => (await get<Bill[]>('/subcontracts/bills/waiting')).find((b) => b.id === id) ?? null

export interface WageSheet {
  id: string
  status: 'draft' | 'approved'
  rows: { id: string; payee_name: string; trades: string | null; man_days: string | number; unpriced_man_days: string | number; advances_recovered: string | number; net: string | number }[]
  totals: Record<'man_days' | 'net' | 'due' | 'paid' | 'advances_recovered' | 'unpriced_man_days', string | number>
}
export const fetchWageSheet = (id: string) => get<WageSheet>(`/labour/wage-sheets/${id}`)

export interface AiEntry {
  id: string
  title: string
  person: string
  app: string
  lines: { label: string; value: string }[]
  /** The person's own words. */
  said: string | null
  flags: string[]
  reason: string | null
  has_photo: boolean
  can_decide: boolean
}
export const fetchAiEntry = (id: string) => get<AiEntry>(`/ai-entries/${encodeURIComponent(id)}`)

export const fetchAiEntryPhoto = (id: string) => picture(`/ai-entries/${encodeURIComponent(id)}/photo`)

/** MOB-29: a client bill still in draft (billing/ra-bills). */
export interface ClientBill {
  id: string
  ref: string
  status: string
  client_name: string | null
  gross: string
  retention: string
  advance_recovery: string
  gst: string
  tds: string
  net: string
  lines: { id: string; work: string; unit: string | null; quantity: string; client_rate: string; amount: string; edited: boolean; suggested_quantity: string }[]
  warnings: { message: string }[]
}
export const fetchClientBill = (id: string) => get<ClientBill>(`/billing/ra-bills/${id}`)

/** MOB-29: one site-day of a trade, and the BOQ lines its labour is on (put there by Mesiri when `auto`). */
export interface LabourGroup {
  site_id: string | null
  site_name: string | null
  date: string
  trade: string | null
  trade_key: string
  man_days: string
  on_lines: { line_id: string; work: string | null; man_days: string }[]
  not_on_a_line: { man_days: string }
  over_allocated: boolean
  suggested_line_id: string | null
  suggested_work: string | null
}
/** One work of the BOQ, to put labour on. */
export interface WorkLine {
  id: string
  boq_code: string | null
  work: string
  section: string
  unit?: string | null
  client_rate?: string | null
}
export const fetchWorkLines = async (projectId: string): Promise<WorkLine[]> => {
  const boq = await get<{ sections: { name: string; lines: Omit<WorkLine, 'section'>[] }[] }>(`/projects/${projectId}/boq`)
  return boq.sections.flatMap((s) => s.lines.map((l) => ({ id: l.id, boq_code: l.boq_code, work: l.work, section: s.name, unit: l.unit, client_rate: l.client_rate })))
}
/** The works whose name, number or part of the BOQ holds every word typed. */
export function findLines(lines: WorkLine[], typed: string): WorkLine[] {
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean)
  return lines.filter((l) => {
    const text = `${l.boq_code ?? ''} ${l.work} ${l.section}`.toLowerCase()
    return words.every((w) => text.includes(w))
  })
}
export const groupKey = (g: LabourGroup) => `${g.site_id}|${g.date}|${g.trade_key}`
/** The same week the list counts (LABOUR_SPLIT_DAYS). */
export const fetchLabourToPlace = (projectId: string, today: string) => {
  const from = new Date(`${today.slice(0, 10)}T12:00:00Z`)
  from.setUTCDate(from.getUTCDate() - 7)
  return get<{ groups: LabourGroup[] }>(`/cost/projects/${projectId}/labour`, { date_from: from.toISOString().slice(0, 10), date_to: today.slice(0, 10), to_confirm: true })
}
/** Where a group would go if confirmed: the lines it is on, and what is left on the suggested one. Null: a person has
 *  to pick. MOB-51: `picked` takes what has no place yet; when nothing is left over (the pick changes a place already
 *  given, or attendance shrank after the split) it takes the whole day of that trade. */
export function placeOf(g: LabourGroup, picked?: WorkLine): { line_id: string; work: string | null; man_days: number }[] | null {
  const left = num(g.not_on_a_line.man_days)
  if (picked) {
    const rest = g.over_allocated || left <= 0 ? [] : g.on_lines.filter((p) => p.line_id !== picked.id).map((p) => ({ line_id: p.line_id, work: p.work, man_days: num(p.man_days) }))
    const on = rest.reduce((sum, p) => sum + p.man_days, 0)
    return [...rest, { line_id: picked.id, work: picked.work, man_days: +(num(g.man_days) - on).toFixed(2) }]
  }
  if (g.over_allocated || (left > 0 && !g.suggested_line_id)) return null
  const parts = g.on_lines.map((p) => ({ line_id: p.line_id, work: p.work, man_days: num(p.man_days) }))
  if (left > 0) {
    const on = parts.find((p) => p.line_id === g.suggested_line_id)
    if (on) on.man_days = +(on.man_days + left).toFixed(2)
    else parts.push({ line_id: g.suggested_line_id as string, work: g.suggested_work, man_days: left })
  }
  return parts.length ? parts : null
}

export interface TaskDetail {
  id: string
  ref: string
  title: string
  notes: string | null
  status: string
  due_date: string | null
  created_by_name: string | null
}
export const fetchTask = (id: string) => get<TaskDetail>(`/tasks/${id}`)

// ── The decisions: each module's own route, the one the dashboard uses ──────

export const confirmSiteDay = (siteId: string, date: string) => post<{ confirmed: number }>(`/dpr/site-days/${siteId}/confirm?date=${date}`)
export const decideRequest = (id: string, action: 'ordered' | 'sent' | 'rejected', note: string) => post<unknown>(`/procurement/requests/${id}/decide`, { action, note: note || null })
export const decideBill = (id: string, decision: 'approve' | 'reject', reason: string) => post<unknown>(`/subcontracts/bills/${id}/${decision}`, { reason })
export const submitClientBill = (id: string) => post<unknown>(`/billing/ra-bills/${id}/submit`)
/** Saves exactly what the page shows, group by group; sent again, a group already saved is saved the same. */
export async function confirmLabour(projectId: string, groups: LabourGroup[], picked: Record<string, WorkLine> = {}): Promise<void> {
  for (const g of groups) {
    const lines = placeOf(g, picked[groupKey(g)])
    if (lines) await put(`/cost/projects/${projectId}/labour`, { site_id: g.site_id, date: g.date, trade: g.trade, lines: lines.map(({ line_id, man_days }) => ({ line_id, man_days })) })
  }
}
export const approveWages = (id: string) => post<unknown>(`/labour/wage-sheets/${id}/approve`)
export const finishTask = (id: string) => post<unknown>(`/tasks/${id}/status`, { status: 'done', note: null })
export const acceptEntry = (id: string) => post<{ note?: string | null }>(`/ai-entries/${encodeURIComponent(id)}/accept`)
export const sendBackEntry = (id: string, reason: string) => post<unknown>(`/ai-entries/${encodeURIComponent(id)}/send-back`, { reason })
export const seenEntry = (id: string) => post<unknown>(`/ai-entries/${encodeURIComponent(id)}/seen`)
