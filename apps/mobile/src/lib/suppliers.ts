import { get, request } from './api'
import { kept } from './kept'

// MOB-57: the company's suppliers, from the dashboard's own routes. The list is for everyone with Finance on; what is
// owed (the ledger) is for the roles that see spending, in their own projects. The server decides both.

export const VENDOR_KINDS = ['supplier', 'subcontractor', 'hire', 'service', 'labour'] as const
export type VendorKind = (typeof VENDOR_KINDS)[number]
export interface Supplier {
  id: string
  name: string
  kind: VendorKind
  status: string
  phone: string | null
  gstin: string | null
  address: string | null
  contact_person: string | null
  credit_days: number | null
}
export interface SupplierLedger {
  summary: { balance: string; overdue: string; unbilled: string; advance_left: string }
  lines: { id: string; date: string; kind: string; title: string; ref: string | null; site: string | null; project: string | null; owe: string | null; paid: string | null }[]
}

export const supplierQueries = (user: string) => ({
  list: { queryKey: ['suppliers', user], staleTime: 60_000, retry: false as const, queryFn: kept(`suppliers:${user}`, async () => (await get<Supplier[]>('/finance/vendors')).filter((v) => v.status === 'active').sort((a, b) => a.name.localeCompare(b.name))) },
  ledger: (id: string) => ({ queryKey: ['money', user, `ledger:${id}`], staleTime: 30_000, retry: false as const, queryFn: kept(`ledger:${user}:${id}`, () => get<SupplierLedger>(`/finance/vendors/${id}/ledger`)) }),
})

export interface SupplierDetails {
  name: string
  kind: VendorKind
  phone: string | null
  contact_person: string | null
  gstin: string | null
  address: string | null
}
/** One name is one supplier: sent again, the server says it is there already. */
export const saveSupplier = (id: string | undefined, body: SupplierDetails) => (id ? request<Supplier>('PATCH', `/finance/vendors/${id}`, { json: body }) : request<Supplier>('POST', '/finance/vendors', { json: body }))

/** A number for wa.me: with the country's code; ten digits are an Indian number. */
export const waNumber = (phone: string) => {
  const d = phone.replace(/\D/g, '').replace(/^0+/, '')
  return d.length === 10 ? `91${d}` : d
}
