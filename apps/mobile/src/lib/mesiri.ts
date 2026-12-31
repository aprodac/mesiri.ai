import { get, patch, post, request, saveToken } from './api'
import type { EntryType } from './entries'
import type { AttendanceLine, AttendanceReport } from './attendance'
export { newKey } from './keys'

// The routes the app uses, all the dashboard's own (shapes mirror apps/dashboard/src/lib).

// ── Signing in ────────────────────────────────────────────────────────────

export interface Me {
  user_id: string
  org_id?: string
  role: string
  name?: string
  full_name?: string
  org_name?: string
  organization_name?: string | null
  /** A learning sample company's own date (YYYY-MM-DD); null for a real company. */
  today?: string | null
}

export const fetchMe = () => get<Me>('/auth/me')

export interface CodeRequested {
  resend_after_s: number
  expires_in_s: number
  /** Only from a test server that sends nothing. */
  dev_code: string | null
}

export const requestCode = (phone: string) => post<CodeRequested>('/auth/code/request', { phone, purpose: 'login' })

export async function loginWithCode(phone: string, code: string): Promise<void> {
  const res = await post<{ access_token: string }>('/auth/code/login', { phone, code })
  await saveToken(res.access_token)
}

export async function loginWithEmail(email: string, password: string): Promise<void> {
  const res = await post<{ access_token: string }>('/auth/login', { email, password })
  await saveToken(res.access_token)
}

// ── Projects and sites ────────────────────────────────────────────────────

export interface Project {
  id: string
  name: string
}

export interface Site {
  id: string
  name: string
  project_id: string
  status?: string
}

export const fetchProjects = () => get<Project[]>('/projects')
export const fetchSites = (projectId: string) => get<Site[]>(`/projects/${projectId}/sites`)

// ── The site's day (the site DPR page's data) ─────────────────────────────

export type SiteDayStatus = 'draft' | 'needs_details' | 'ready' | 'in_review' | 'approved' | 'published' | 'not_reported'

export interface SiteDayItem {
  site_id: string
  site_name: string
  project_id: string
  project_name: string
  status: SiteDayStatus
  missing_sections: { blocking: string[]; optional: string[] } | null
  site_working: 'full' | 'half' | 'none' | null
  workers: number
  work_items: number
  photos: number
  open_issues: number
  materials: number
  issues_today: number
  progress_updates: number
  last_update_at: string | null
  last_update_by: string | null
  latest_update: string | null
}

export interface SiteDayMaterialLine {
  material_name: string | null
  unit: string | null
  received: string
  used: string
  adjusted: string
  closing: string | null
  beyond_stock: boolean
}

export interface SiteDayReport {
  activity_count: number
  evidence_count: number
  labour: { headcount: number; named_count: number; trades: { trade: string; headcount: number }[] }
  materials: SiteDayMaterialLine[]
  conditions: {
    weather: 'sunny' | 'cloudy' | 'rainy' | 'windy' | 'extreme_heat' | null
    site_working: 'full' | 'half' | 'none' | null
    tomorrow_plan: string | null
    hours_lost: string | null
  }
}

export interface ReviewItem {
  id: string
  fact_type: EntryType
  section: 'work' | 'labour' | 'materials' | 'issues'
  title: string | null
  detail: string | null
  review: 'draft' | 'confirmed'
  quantities?: { work_type: string | null; quantity: string; unit: string }[]
  evidence_count?: number
  severity?: string | null
  status?: string | null
}

export interface SiteDayDetail {
  date: string
  site_id: string
  project_id: string
  day: SiteDayItem | null
  report: SiteDayReport
  report_with_drafts?: SiteDayReport
  items: ReviewItem[]
  drafts: number
}

export const fetchSiteDay = (siteId: string, date: string) => get<SiteDayDetail>(`/dpr/site-days/${siteId}`, { date })

export type Weather = NonNullable<SiteDayReport['conditions']['weather']>

export const setConditions = (
  siteId: string,
  date: string,
  conditions: { weather?: Weather | null; site_working?: 'full' | 'half' | 'none' | null; tomorrow_plan?: string | null },
) => patch<unknown>(`/dpr/site-days/${siteId}/conditions`, conditions, { date })

/** The project's report: as it would go out now (or as it went), and whether it has. Nothing is written by reading it. */
export interface ProjectDay {
  /** `new_since_sent`: today's has gone and something was saved after it, so it can go again (WA-279). */
  project: { sent: boolean; new_since_sent?: boolean; send_requested: boolean; auto_generate_dpr: boolean; dpr_send_deadline: string | null }
  report: { sites: { site_name: string; reported: boolean }[] } | null
}

export const fetchProjectDay = (projectId: string, date: string) => get<ProjectDay>(`/dpr/projects/${projectId}/day`, { date })

export const sendDprNow = (projectId: string) => post<unknown>(`/dpr/projects/${projectId}/send`)

// ── Stock and requests ────────────────────────────────────────────────────

export interface StockRow {
  site_id: string | null
  material_id: string
  material_name: string
  unit: string
  closing: string
  used: string
  received: string
  days_left: number | null
  on_order?: string
  running_low: boolean
}

// A site filter is refused for a site-scoped person (a site engineer) unless the project comes with it.
export const fetchStock = (projectId: string, siteId: string) =>
  get<StockRow[]>('/materials/stock-summary', { project_id: projectId, site_id: siteId })

export type RequestStatus = 'waiting' | 'ordered' | 'sent' | 'done' | 'rejected' | 'cancelled'

export interface MaterialRequest {
  id: string
  ref: string
  project_id: string
  site_id: string
  site_name: string
  requested_by_name: string | null
  needed_by: string | null
  purpose: string | null
  status: RequestStatus
  decision_note: string | null
  created_at: string
  lines: { id: string; material_id: string; unit_id: string; material: string; quantity: string; unit_name: string; unit: string }[]
  may_cancel?: boolean
  may_edit?: boolean
  may_reopen?: boolean
  orders: { id: string; ref: string; vendor_name: string; status: string }[]
}

export const fetchRequests = (projectId: string, siteId: string) =>
  get<{ items: MaterialRequest[] }>('/procurement/requests', { status: 'all', project_id: projectId, site_id: siteId })

/** MOB-40: one request, and what the person who asked may still do with it. */
export const requestQuery = (id: string) => ({ queryKey: ['requests', 'one', id], queryFn: () => get<MaterialRequest & { project_name: string }>(`/procurement/requests/${id}`) })
export const takeBackRequest = (id: string) => request<unknown>('POST', `/procurement/requests/${id}/cancel`, { json: {} })
export const bringBackRequest = (id: string) => request<unknown>('POST', `/procurement/requests/${id}/reopen`, { json: {} })
/** The lines replace the ones there: a line left out is taken off. */
export const changeRequest = (id: string, change: { lines: { id?: string; material_id: string; unit_id: string; quantity: string }[]; needed_by?: string }) => request<unknown>('PATCH', `/procurement/requests/${id}`, { json: change })

// ── Mesiri: the same assistant as WhatsApp (the dashboard's Tell Mesiri door) ──

export interface ReplyOption {
  id: string
  title: string
  description?: string | null
}

export interface AssistantReply {
  type: 'text' | 'buttons' | 'list'
  text: string
  buttons: ReplyOption[]
  list_rows: ReplyOption[]
  button_label?: string | null
}

/** MOB-05: one entry on the person's list waiting for Save, as data (web_assistant ReadyEntry). */
export interface ReadyEntry {
  line: number
  tool: string
  method: string
  path: string
  params: Record<string, unknown>
  body: Record<string, unknown>
  summary: string
  /** Sent as Idempotency-Key when the app saves it, so the assistant's own Save later can't record it twice. */
  key: string
  /** The assistant's own Remove tap for this line. */
  remove_id: string | null
}

export interface AssistantResponse {
  message_id: string
  replies: AssistantReply[]
  /** A voice note's words, as Mesiri heard them. */
  transcript: string | null
  /** The list waiting for Save after this message; null when it could not be read. */
  ready?: ReadyEntry[] | null
}

/** A voice note plus the model usually answers in 5–20 s; the door waits up to a minute. */
const ASSISTANT_TIMEOUT_MS = 90_000

/** MOB-07: the message's own id, so the same message sent again from the phone's queue is answered once. */
const once = (messageId?: string) => (messageId ? { 'X-Mesiri-Message-Id': messageId } : undefined)

export const sendText = (text: string, messageId?: string) =>
  request<AssistantResponse>('POST', '/assistant/messages', {
    json: { text },
    timeoutMs: ASSISTANT_TIMEOUT_MS,
    headers: once(messageId),
  })

export const sendTap = (id: string) =>
  post<AssistantResponse>('/assistant/messages', { interactive_reply_id: id }, ASSISTANT_TIMEOUT_MS)

/** A recording from the phone: AAC in MP4 (.m4a) on Android and iPhone; Ogg from a browser. */
export const sendVoice = (audio: Blob, contentType: string, messageId?: string) =>
  request<AssistantResponse>('POST', '/assistant/messages/voice', {
    body: audio,
    contentType,
    timeoutMs: ASSISTANT_TIMEOUT_MS,
    headers: once(messageId),
  })

/** MOB-17: a photo (JPEG): a bill, a delivery slip or the site, read by the assistant as on WhatsApp. */
export const sendPhoto = (photo: Blob, caption: string, messageId?: string) =>
  request<AssistantResponse>('POST', '/assistant/messages/photo', {
    query: { caption },
    body: photo,
    contentType: 'image/jpeg',
    timeoutMs: ASSISTANT_TIMEOUT_MS,
    headers: once(messageId),
  })

export interface SitePhoto {
  id: string
  /** The day of the work it is on. */
  work_date: string | null
  /** The work (or problem) it is on. */
  parent_title: string | null
  caption: string | null
  /** A short-lived link; null when the photo can't be reached. */
  url: string | null
}

/** The site's photos, newest day first (the Photos page's own route). */
export const fetchPhotos = async (projectId: string, siteId: string, date: string) =>
  (await get<{ items: SitePhoto[] }>('/progress/gallery', { project_id: projectId, site_id: siteId, limit: 100 })).items.filter((p) => p.work_date === date && p.url)

// ── Forms (MOB-05): the routes the dashboard's own forms post to ─────────

export interface CatalogMaterial {
  id: string
  name: string
  default_unit: string | null
  default_unit_id: string | null
  category?: string | null
}

export interface Unit {
  id: string
  code: string
  display_name: string
}

export const fetchMaterials = () => get<{ items: CatalogMaterial[]; total: number }>('/materials', { is_active: true, limit: 200 })
export const fetchUnits = () => get<{ items: Unit[] }>('/materials/units-of-measure')

/** Save one record as the dashboard does; the key makes a second send (a retry, or the assistant's Save of the
 * same entry) answer with the first instead of recording it again. */
export const saveRecord = (method: string, path: string, body: Record<string, unknown>, key: string) =>
  request<unknown>(method, path, {
    json: body,
    headers: { 'Idempotency-Key': key },
    // A photo inside takes longer than a form on a weak signal.
    timeoutMs: 'photo' in body || 'file' in body || 'data_base64' in body ? 120_000 : undefined,
  })

// ── One field, spoken into (MOB-06) ─────────────────────────────────────────

export interface Dictated {
  /** The words in English: what goes in the field. */
  text: string
  /** The words as heard, when different (their language). */
  heard: string | null
  language: string | null
}

/** Just the words of a short recording, for one field: no message to Mesiri, nothing prepared or saved. */
export const dictate = (audio: Blob, contentType: string) =>
  request<Dictated>('POST', '/assistant/dictate', { body: audio, contentType, timeoutMs: 60_000 })

// ── Attendance (MOB-16): the Labour page's own routes ─────────────────────

/** Every report of a site between two days, with its lines (what each said, as sent). */
export async function fetchAttendance(projectId: string, siteId: string, from: string, to: string): Promise<AttendanceReport[]> {
  const page = await get<{ items: Omit<AttendanceReport, 'lines'>[]; lines: Record<string, AttendanceLine[]> | null }>('/labour/attendance', {
    project_id: projectId,
    site_id: siteId,
    date_from: from,
    date_to: to,
    with_lines: true,
    limit: 100,
  })
  return page.items.map(({ id, occurred_date, created_at }) => ({ id, occurred_date, created_at, lines: page.lines?.[id] ?? [] }))
}

/** A person on the company's register: only what the form needs is kept on the phone (no phone number). */
export interface Worker {
  id: string
  name: string
  trade: string | null
  contractor: string | null
  site_id: string | null
  /** Their day's wage, for the wage sheet; null when paid by the month or not set. */
  daily_wage: string | null
}

interface RegisterWorker {
  id: string
  name: string
  trade: string | null
  contractor: string | null
  site_id: string | null
  default_daily_wage: string | null
  wage_basis?: string
}

export async function fetchWorkers(): Promise<Worker[]> {
  const all: RegisterWorker[] = []
  for (let more = true; more && all.length < 2000; ) {
    const page = await get<{ items: RegisterWorker[]; total: number }>('/labour/workers', { status: 'active', limit: 200, offset: all.length })
    all.push(...page.items)
    more = page.items.length > 0 && all.length < page.total
  }
  return all.map((w) => ({
    id: w.id,
    name: w.name,
    trade: w.trade,
    contractor: w.contractor,
    site_id: w.site_id,
    daily_wage: (w.wage_basis ?? 'day') === 'day' ? w.default_daily_wage : null,
  }))
}
