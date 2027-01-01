import { get, post, request } from './api'
import type { ClientBill } from './approvals'

// MOB-69: the bills sent to the client (the dashboard's RA bills, billing/router.py): made from the work measured and not
// billed yet, put right, sent, and what the client passed. Only for who sees client bills; live, never queued.

export interface Bill extends ClientBill {
  project_id: string
  project_name: string
  bill_date: string
  certified_amount: string | null
  certified_on: string | null
}
const PATH = '/billing/ra-bills'
export const billsQuery = (projectId: string) => ({ queryKey: ['bills', projectId], staleTime: 30_000, queryFn: () => get<Omit<Bill, 'lines' | 'warnings'>[]>(PATH, { project_id: projectId }) })
export const billQuery = (id: string) => ({ queryKey: ['bills', 'one', id], staleTime: 15_000, queryFn: () => get<Bill>(`${PATH}/${id}`) })
/** The server allows one draft a project, so a second send is refused, never a second bill. */
export const makeBill = (projectId: string) => post<Bill>(`/projects/${projectId}/ra-bills`)
export const setBillQuantity = (id: string, lineId: string, quantity: string) => request<Bill>('PUT', `${PATH}/${id}/lines/${lineId}`, { json: { quantity } })
export const passBill = (id: string, certified_amount: string) => post<Bill>(`${PATH}/${id}/certify`, { certified_amount })
export const withdrawBill = (id: string) => post<Bill>(`${PATH}/${id}/cancel`)
export const removeBill = (id: string) => request<unknown>('DELETE', `${PATH}/${id}`)
