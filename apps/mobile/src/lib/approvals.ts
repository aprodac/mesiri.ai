import { get, post } from './api'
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
export const rupees = (v: string | number | null | undefined) => `${num(v) < 0 ? '−' : ''}₹${Math.abs(num(v)).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`

// ── What a decision is made on ──────────────────────────────────────────────

export interface RequestDetail extends Omit<MaterialRequest, 'lines'> {
  project_name: string
  lines: {
    id: string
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
export const approveWages = (id: string) => post<unknown>(`/labour/wage-sheets/${id}/approve`)
export const finishTask = (id: string) => post<unknown>(`/tasks/${id}/status`, { status: 'done', note: null })
export const acceptEntry = (id: string) => post<{ note?: string | null }>(`/ai-entries/${encodeURIComponent(id)}/accept`)
export const sendBackEntry = (id: string, reason: string) => post<unknown>(`/ai-entries/${encodeURIComponent(id)}/send-back`, { reason })
export const seenEntry = (id: string) => post<unknown>(`/ai-entries/${encodeURIComponent(id)}/seen`)
