import { fileBody, get, isWeb, post, request } from './api'
import { kept } from './kept'

// The site's day-to-day beyond the report, from the dashboard's own routes: orders to come (MOB-20), the stock count
// (MOB-20) and the machines' day (MOB-21).

export interface OrderLine {
  id: string
  material: string
  unit: string
  quantity: string
  received: string
  pending: string
}

export interface Order {
  id: string
  ref: string
  site_id: string
  site_name: string
  vendor_id?: string
  vendor_name: string
  status: 'open' | 'part' | 'received' | 'closed' | 'cancelled'
  expected_date: string | null
  notes: string | null
  lines: OrderLine[]
  may_receive: boolean
  may_cancel?: boolean
  may_close?: boolean
}

/** MOB-42: cancel an order nothing came against, or close one the rest of which will not come. */
export const stopOrder = (id: string, how: 'cancel' | 'close', reason: string) => post<unknown>(`/procurement/orders/${id}/${how}`, { reason })


/** The site's orders still to come, the earliest first; one with no date last. */
export const ordersQuery = (projectId: string, siteId: string) => ({
  queryKey: ['orders', siteId],
  queryFn: kept(`orders:${siteId}`, async () =>
    (await get<{ items: Order[] }>('/procurement/orders', { status: 'all', project_id: projectId, site_id: siteId })).items
      .filter((o) => o.status === 'open' || o.status === 'part')
      .sort((a, b) => (a.expected_date ?? '9').localeCompare(b.expected_date ?? '9')),
  ),
})

export interface MachineLog {
  id: string
  equipment_id: string
  machine: string
  event_type: string
  worked_hours: string | null
  idle_hours: string | null
  breakdown_hours: string | null
  breakdown_reason: string | null
  fuel_litres: string | null
  operator_name: string | null
  notes: string | null
}

export interface MachineDay {
  items: MachineLog[]
  /** At the site with nothing told for the day. */
  missing: { id: string; ref: string; name: string; operator_name: string | null }[]
}

export const machinesQuery = (projectId: string, siteId: string, date: string) => ({
  queryKey: ['machines', siteId, date],
  queryFn: kept(`machines:${siteId}:${date}`, () => get<MachineDay>('/equipment/logs', { date, project_id: projectId, site_id: siteId })),
})

// MOB-43: where a machine is, and its hire. A machine is at one site at a time; the server keeps the history.
export interface Machine {
  id: string
  ref: string
  name: string
  status: 'active' | 'off_hire' | 'retired'
  ownership: string
  site_id: string | null
  site_name: string | null
  operator_name: string | null
  last_service_on: string | null
  service: { left: string; status: 'ok' | 'soon' | 'due'; last_on: string | null } | null
}
/** Every machine the person may see that is not retired. */
export const fleetQuery = { queryKey: ['machines', 'fleet'], queryFn: kept('fleet', async () => (await get<{ items: Machine[] }>('/equipment', { status: 'current' })).items) }
export const moveMachine = (id: string, siteId: string) => post<unknown>(`/equipment/${id}/move`, { site_id: siteId })
export const hireBack = (id: string, siteId: string) => post<unknown>(`/equipment/${id}/on-hire`, { site_id: siteId })
export const offHire = (id: string, notes: string) => post<unknown>(`/equipment/${id}/off-hire`, { notes: notes || null })
export const serviced = (id: string, notes: string) => post<unknown>(`/equipment/${id}/service`, { notes: notes || null })

/** MOB-48: a day's log saved by mistake. It stays in the history as taken back; the machine is untold again. */
export const takeBackLog = (logId: string) => request('DELETE', `/equipment/logs/${logId}`)

export const COUNT_REASONS = ['wastage', 'theft', 'wrong_entry', 'unrecorded_use', 'found', 'other'] as const
export type CountReason = (typeof COUNT_REASONS)[number]

export interface CountLine {
  material_id: string
  material: string
  unit: string
  book: string
  counted: string | null
  difference: string | null
  reason: CountReason | null
}

export interface StockCount {
  id: string
  ref: string
  status: 'open' | 'approved' | 'cancelled'
  site_name: string
  project_name: string
  counts: { lines: number; counted: number; not_counted: number; differing: number }
  may_approve: boolean
  lines: CountLine[]
}

/** The site's open count with its lines, or null when there is none. */
export const openCountQuery = (siteId: string) => ({
  queryKey: ['stock-count', siteId],
  queryFn: kept(`stock-count:${siteId}`, async () => {
    const page = await get<{ items: { id: string }[] }>('/materials/stock-counts', { status: 'open', site_id: siteId })
    return page.items.length ? get<StockCount>(`/materials/stock-counts/${page.items[0].id}`) : null
  }),
})

export const countQuery = (id: string) => ({ queryKey: ['stock-count', 'one', id], queryFn: kept(`stock-count-one:${id}`, () => get<StockCount>(`/materials/stock-counts/${id}`)) })
export const startCount = (siteId: string, scope: 'top' | 'all') => post<StockCount>('/materials/stock-counts', { site_id: siteId, scope })
export const approveCount = (id: string) => post<StockCount>(`/materials/stock-counts/${id}/approve`)

/** MOB-21: what an expense can be for. */
export const expenseCategoriesQuery = {
  queryKey: ['expense-categories'],
  queryFn: kept('expense-categories', async () => (await get<{ id: string; name: string; status: string }[]>('/expenses/categories')).filter((c) => c.status === 'active')),
}

export interface ProjectDocument {
  id: string
  folder: string
  number: string | null
  title: string
  revision: string | null
  /** A drawing set's sheets (UX-82). */
  sheets?: { page: number; number: string; title: string }[]
}

/** MOB-21: the project's papers, the current revision of each. */
export const documentsQuery = (projectId: string) => ({
  queryKey: ['documents', projectId],
  queryFn: kept(`documents:${projectId}`, () => get<{ documents: ProjectDocument[]; sees_restricted?: boolean }>(`/projects/${projectId}/documents`, { status: 'current' })),
})
/** MOB-45: a file or a photo of a paper, kept with the project. Live: a file can be 25 MB, too big to keep waiting.
 *  Sent twice, the server says it is kept already. What is left out (folder, number) it reads from the file. */
export async function addDocument(projectId: string, f: { uri: string; name: string; type: string }, title: string, folder: string | null, validUntil: string | null) {
  const form = new FormData()
  if (isWeb) form.append('file', await fileBody(f.uri), f.name)
  else form.append('file', { uri: f.uri, name: f.name, type: f.type } as unknown as Blob)
  if (title.trim()) form.append('title', title.trim())
  if (folder) form.append('folder', folder)
  if (validUntil) form.append('valid_until', validUntil)
  return request<ProjectDocument>('POST', `/projects/${projectId}/documents`, { body: form as unknown as BodyInit, timeoutMs: 180_000 })
}
/** A short-lived link to the file itself. */
export const documentLink = async (id: string) => (await get<{ url: string | null }>(`/documents/${id}`)).url
