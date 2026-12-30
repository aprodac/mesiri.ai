import { get, patch, post, request } from './api'

// MOB-35: one thing told today, put right or taken back. The dashboard's own routes; live, never queued, because the
// server says whether the day is still open.

export type EntryType = 'activity' | 'labour_report' | 'material_receipt' | 'material_usage' | 'site_issue'

export interface WorkEntry {
  id: string
  work_type: string | null
  narrative: string | null
  quantities: { id: string; quantity: string; unit: string | null }[]
}

export const workEntryQuery = (id: string) => ({ queryKey: ['work-entry', id], queryFn: () => get<WorkEntry>(`/progress/activities/${id}`) })

export const correctWork = (id: string, change: { work_type?: string; narrative?: string | null; quantity?: string }) => patch<WorkEntry>(`/progress/activities/${id}`, change)

/** Who may take back a delivery or a use that is already in the books (the server's ADJUSTMENT_ROLES). */
export const mayReverseStock = (role?: string) => ['admin', 'project_manager'].includes((role ?? '').toLowerCase())

/** Take one entry back, each through its own undo: a draft is refused, work is removed, stock is moved back. */
export function takeBack(type: EntryType, id: string, draft: boolean, reason: string): Promise<unknown> {
  if (draft) return post(`/dpr/facts/${type}/${id}/reject`, { reason })
  if (type === 'activity') return request('DELETE', `/progress/activities/${id}`, { json: { reason } })
  return post(`/materials/${type === 'material_receipt' ? 'inflows' : 'outflows'}/${id}/reverse`, { reason_note: reason })
}
