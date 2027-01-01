import { get, request } from './api'
import { kept } from './kept'
import { num } from './approvals'

// MOB-59: quotations, from the dashboard's own routes (backend domains/procurement/rfqs_router.py). Every price is
// compared as it costs the company, which the server works out; the app only shows it.

export interface QuoteCell {
  rfq_vendor_id: string
  lowest: boolean
  cost?: string
  /** The cost of the item's whole quantity. */
  amount?: string
  rate_entered?: string
  gst_percent?: string | null
  rate_includes_gst?: boolean | null
  brand?: string | null
  remark?: string | null
}
export interface QuoteLine {
  id: string
  material: string
  unit: string
  quantity: string
  awarded_quote_line_id: string | null
  /** Cheapest first. */
  quotes: QuoteCell[]
  last_paid: { rate: string; vendor_name: string } | null
}
export interface QuoteSupplier {
  rfq_vendor_id: string
  vendor_id: string
  name: string
  phone: string | null
  status: 'invited' | 'quoted' | 'declined'
  sent_at: string | null
  delivery_days: number | null
  valid_until: string | null
  payment_days: number | null
  their_ref: string | null
  notes: string | null
  lines_quoted: number
  total: string | null
  complete: boolean
}
export interface Quotation {
  id: string
  ref: string
  project_name: string
  site_name: string
  request: { id: string; ref: string } | null
  status: 'open' | 'ready' | 'awarded' | 'closed' | 'cancelled'
  due_date: string | null
  needed_by: string | null
  terms: string | null
  status_note: string | null
  created_at: string
  counts: { invited: number; quoted: number; declined: number }
  orders: { id: string; ref: string }[]
  lines: QuoteLine[]
  suppliers: QuoteSupplier[]
  may_award: boolean
  may_edit: boolean
  may_cancel: boolean
  may_record: boolean
}

const PATH = '/procurement/rfqs'
export const quoteQueries = (user: string) => ({
  list: { queryKey: ['quotes', user], staleTime: 30_000, retry: false as const, queryFn: kept(`quotes:${user}`, async () => (await get<{ items: Quotation[] }>(PATH)).items) },
  one: (id: string) => ({ queryKey: ['quotes', user, id], staleTime: 15_000, retry: false as const, queryFn: kept(`quote:${user}:${id}`, () => get<Quotation>(`${PATH}/${id}`)) }),
})

/** Who the server lets ask for prices (may_act_on_material_requests): shown to them only. */
export const asksPrices = (role?: string | null) => ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'PROJECT_MANAGER'].includes((role ?? '').toUpperCase())

export const askForQuotes = (key: string, body: ({ request_id: string } | { project_id: string; site_id: string; lines: { material_id: string; unit_id: string | null; quantity: string }[] }) & { vendor_ids: string[]; suppliers: string[]; due_date: string | null }) =>
  request<Quotation>('POST', PATH, { json: body, headers: { 'Idempotency-Key': key } })
/** Adding one who is on it already changes nothing. */
export const askAnother = (id: string, supplier: string) => request<Quotation>('POST', `${PATH}/${id}/suppliers`, { json: { supplier } })
export const markSent = (id: string, supplier: string) => request<Quotation>('POST', `${PATH}/${id}/suppliers/${supplier}/sent`)
export const wontQuote = (id: string, supplier: string) => request<Quotation>('POST', `${PATH}/${id}/suppliers/${supplier}/decline`, { json: {} })
/** A quote replaces the one before it, whole: what the app does not ask (validity, credit, brand) is sent back as it was. */
export const recordQuote = (
  id: string,
  body: Pick<QuoteSupplier, 'vendor_id' | 'delivery_days' | 'valid_until' | 'payment_days' | 'their_ref' | 'notes'> & {
    lines: { rfq_line_id: string; rate: string; gst_percent?: string; rate_includes_gst?: boolean; brand?: string | null; remark?: string | null }[]
  },
) => request<Quotation>('POST', `${PATH}/${id}/quotes`, { json: body })
/** Ordered once: the quotation is closed by it, so a second send is refused. */
export const orderFrom = (id: string, body: { picks: { rfq_line_id: string; vendor_id: string }[]; reason: string | null; confirm_duplicate: boolean }) =>
  request<Quotation>('POST', `${PATH}/${id}/award`, { json: { mode: 'picks', ...body } })
export const closeQuotes = (id: string) => request<Quotation>('POST', `${PATH}/${id}/close`, { json: {} })

/** What the supplier gets on WhatsApp: the dashboard's own words (apps/dashboard/src/lib/rfqs.ts rfqMessage). */
export function askText(q: Quotation, company?: string | null): string {
  const day = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })
  return [
    `*Request for quotation ${q.ref}*`,
    company ? `From: ${company}` : null,
    `Deliver to: ${q.project_name} › ${q.site_name}`,
    q.needed_by ? `Needed by: ${day(q.needed_by)}` : null,
    '',
    ...q.lines.map((l) => `• ${l.material}: ${num(l.quantity).toLocaleString('en-IN', { maximumFractionDigits: 3 })} ${l.unit}`),
    '',
    'Please quote for each item: rate per unit, GST % and whether the rate includes it, delivery days, and how long the rate is valid.',
    q.terms ? `Terms: ${q.terms}` : null,
    q.due_date ? `Please reply by ${day(q.due_date)}.` : null,
  ]
    .filter((x) => x !== null)
    .join('\n')
}
