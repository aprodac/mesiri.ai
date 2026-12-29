import { get } from './api'
import { kept } from './kept'
import type { Order } from './site-ops'

// MOB-25: the office's Today, from the routes the dashboard's own Home reads (role-home.tsx), read only. What a role
// may not see the API refuses, and that figure is left out.

export interface SiteToday {
  site_id: string
  site_name: string
  project_name: string
  workers: number
  work_items: number
  open_issues: number
  drafts: number
  last_update_at: string | null
}

const base = { retry: false, staleTime: 60_000 } as const
const read = <T,>(user: string, name: string, path: string, params?: Record<string, string>) => ({ ...base, queryKey: ['office', user, name, params], queryFn: kept(`office:${user}:${name}`, () => get<T>(path, params)) })

/** Each keeps its answer under the person's own id: a phone passed on never shows the last person's money. */
export const officeQueries = (user: string, date: string) => ({
  sites: read<{ items: SiteToday[] }>(user, 'sites', '/dpr/site-days', { date }),
  orders: read<{ items: Order[] }>(user, 'orders', '/procurement/orders', { status: 'all' }),
  books: read<{ this_month: { net_profit: string }; cash_bank?: { accounts: unknown[]; total: string }; gst_this_month?: { payable: string }; tds_to_deposit?: string }>(user, 'books', '/accounts/home'),
  receivables: read<{ outstanding: string; buckets: Record<string, string> }>(user, 'receivables', '/billing/receivables'),
  stage: read<{ short: string }>(user, 'stage', '/billing/payment-alerts'),
  payables: read<{ totals: { payable: string; overdue: string; unbilled: string } }>(user, 'payables', '/finance/vendors/payables'),
  wages: read<{ due: number; drafts: number }>(user, 'wages', '/labour/pay/summary'),
  portfolio: read<{ projects: { name: string; colour: string }[] }>(user, 'portfolio', '/cost/portfolio'),
})
