import { get, post, request } from './api'
import { kept } from './kept'

// MOB-41: material going back to a supplier, from the dashboard's own routes (/procurement/returns). The server
// decides what leaves stock and writes the debit note; only the office records and settles one.

export const REASONS = ['damaged', 'wrong_size', 'quality_failed', 'excess', 'short'] as const
export type ReturnReason = (typeof REASONS)[number]

export interface MaterialReturn {
  id: string
  ref: string
  status: 'waiting' | 'sent' | 'settled' | 'cancelled'
  vendor_name: string
  site_id: string
  site_name: string
  project_name: string
  returned_on: string
  notes: string | null
  lines: { id: string; material: string; unit: string; quantity: string; reason: ReturnReason }[]
  /** Only for the roles that see spending. */
  total?: string | null
  may_send: boolean
  may_settle: boolean
  may_cancel: boolean
}

/** A delivery something of which can still go back. */
export interface ReturnSource {
  receipt_id: string
  date: string
  material: string
  unit: string
  left: string
}

/** The site's returns not settled yet: waiting for the supplier, or gone and not made good. */
export const openReturnsQuery = (projectId: string, siteId: string) => ({
  queryKey: ['returns', siteId],
  queryFn: kept(`returns:${siteId}`, async () => (await get<{ items: MaterialReturn[] }>('/procurement/returns', { status: 'open', project_id: projectId, site_id: siteId })).items),
})
export const returnQuery = (id: string) => ({ queryKey: ['returns', 'one', id], queryFn: () => get<MaterialReturn>(`/procurement/returns/${id}`) })
export const sourcesQuery = (vendorId: string, siteId: string) => ({
  queryKey: ['returns', 'sources', vendorId, siteId],
  queryFn: async () => (await get<{ items: ReturnSource[] }>('/procurement/returns/sources', { vendor_id: vendorId, site_id: siteId })).items,
})

export const sendBack = (
  key: string,
  body: { vendor_id: string; project_id: string; site_id: string; notes: string | null; lines: { receipt_id: string; quantity: string; reason: ReturnReason }[]; photos: { content_type: string; data_base64: string }[] },
) => request<{ id: string }>('POST', '/procurement/returns', { json: body, headers: { 'Idempotency-Key': key } })
export const returnCollected = (id: string, by: string) => post<unknown>(`/procurement/returns/${id}/sent`, { collected_by: by || null })
export const settleReturn = (id: string, how: 'replacement' | 'credit', note: string) => post<unknown>(`/procurement/returns/${id}/settle`, { how, note: note || null })
export const cancelReturn = (id: string, reason: string) => post<unknown>(`/procurement/returns/${id}/cancel`, { reason })

/** What to read again after any of them: stock moves, and so does what is owed. */
export const RETURN_STALE = ['returns', 'stock', 'office', 'money']
