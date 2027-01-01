import { get, post } from './api'
import { kept } from './kept'

// MOB-67: the work given to subcontractors (the dashboard's own routes). The server leaves rates, amounts and bills
// out for a person who does not see spending, so nothing here has to hide them.

export interface OrderLine {
  id: string
  description: string
  unit: string
  quantity: string
  measured: string
  /** Told by the subcontractor, not checked yet. */
  proposed: string
  remaining: string
  over_agreed: boolean
}
export interface WorkOrder {
  id: string
  ref: string
  status: 'draft' | 'issued' | 'completed' | 'closed' | 'cancelled'
  title: string | null
  vendor_id: string
  vendor_name: string
  site_id: string | null
  site_name: string | null
  start_date: string | null
  end_date: string | null
  terms: string | null
  lines: OrderLine[]
  totals: { progress_pct: string; value?: string; billed?: string; paid?: string; payable_now?: string }
  with_money: boolean
}
export interface Measured {
  id: string
  line_id: string
  description: string
  unit: string
  measured_on: string
  quantity: string
  notes: string | null
  status: 'confirmed' | 'proposed' | 'rejected'
  who: string | null
}
export interface WorkOrderPage extends WorkOrder {
  measurements: Measured[]
  team: { man_days: string; days: number; last: string | null }
}
/** Work told on site that may be theirs and is on no line yet. */
export interface ToldWork {
  activity_quantity_id: string
  date: string
  quantity: string
  unit: string
  work: string | null
  line_id: string | null
  line: string | null
  likely: boolean
}

const at = (id: string) => `/subcontracts/work-orders/${id}`

/** The orders being worked on at this site, or given for the whole project; those just finished after them. */
export const workOrdersQuery = (projectId: string, siteId: string) => ({
  queryKey: ['work-orders', projectId, siteId],
  staleTime: 30_000,
  queryFn: kept(`work-orders:${projectId}:${siteId}`, async () =>
    (await get<{ work_orders: WorkOrder[] }>('/subcontracts/work-orders', { project_id: projectId })).work_orders
      .filter((w) => mayMeasure(w) && (!w.site_id || w.site_id === siteId))
      .sort((a, b) => Number(a.status === 'completed') - Number(b.status === 'completed')),
  ),
})
export const workOrderQuery = (id: string) => ({ queryKey: ['work-orders', 'one', id], staleTime: 30_000, queryFn: kept(`work-order:${id}`, () => get<WorkOrderPage>(at(id))) })
export const toldWorkQuery = (id: string) => ({
  queryKey: ['work-orders', 'told', id],
  staleTime: 30_000,
  retry: false as const,
  queryFn: async () => (await get<ToldWork[]>(`${at(id)}/site-work`)).filter((x) => x.likely && x.line_id),
})

/** Work is measured on an order that was given (the server's rule). */
export const mayMeasure = (w: WorkOrder) => w.status === 'issued' || w.status === 'completed'
export const measurePath = (id: string) => `${at(id)}/measurements`
export const decideMeasured = (id: string, what: 'confirm' | 'reject' | 'remove') => post<unknown>(`/subcontracts/measurements/${id}/${what}`, {})
export const countTold = (id: string, x: ToldWork) => post<unknown>(`${at(id)}/site-work`, { activity_quantity_id: x.activity_quantity_id, line_id: x.line_id })
