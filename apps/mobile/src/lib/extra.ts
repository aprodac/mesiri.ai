import { get, post, request } from './api'

// MOB-68: extra work the client asked for (the dashboard's Variations, billing/variations.py): priced, told, decided by
// the client; a yes puts it in the BOQ. Only for who sees client bills; live, never queued.

export interface Extra {
  id: string
  ref: string
  site: string | null
  kind: 'new' | 'more'
  title: string
  description: string | null
  line: { code: string | null; work: string } | null
  unit: string
  quantity: string
  client_rate: string
  amount: string
  cost_estimate: string | null
  margin: string | null
  days_added: number | null
  asked_by: string | null
  asked_on: string
  status: 'draft' | 'sent' | 'approved' | 'rejected' | 'cancelled'
  decided_on: string | null
  decided_by: string | null
  decision_note: string | null
  waiting_days: number | null
  done: string | null
  billed: string | null
}

export const extrasQuery = (projectId: string) => ({
  queryKey: ['extra', projectId],
  staleTime: 30_000,
  queryFn: () => get<{ items: Extra[]; summary: { waiting: string; approved: string } }>('/billing/variations', { project_id: projectId }),
})
export const extraQuery = (id: string) => ({ queryKey: ['extra', 'one', id], staleTime: 30_000, queryFn: () => get<Extra>(`/billing/variations/${id}`) })
export const isOpen = (x: Extra) => x.status === 'draft' || x.status === 'sent'

export interface NewExtra {
  kind: 'new' | 'more'
  title: string
  line_id: string | null
  site_id: string | null
  unit: string | null
  quantity: string
  client_rate: string
  cost_estimate: string | null
  days_added: number | null
  asked_by: string | null
  send: boolean
}
export const addExtra = (key: string, projectId: string, body: NewExtra) => request<Extra>('POST', `/projects/${projectId}/variations`, { json: body, headers: { 'Idempotency-Key': key } })
export const moveExtra = (id: string, to: 'send' | 'approve' | 'reject' | 'cancel', body: { decided_by?: string; note?: string } = {}) => post<Extra>(`/billing/variations/${id}/${to}`, body)

/** The units work is priced in, the one-price one first; those the server does not have are left out. */
export const WORK_UNITS = ['ls', 'sqft', 'sqm', 'rft', 'rm', 'cum', 'cft', 'nos']
