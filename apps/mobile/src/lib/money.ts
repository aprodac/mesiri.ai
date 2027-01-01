import { get, request } from './api'
import { kept } from './kept'

// MOB-30: money to collect and to pay, from the dashboard's own routes. Read under the person's own id (a phone passed
// on never shows the last person's money). Recording money is sent live, never queued: it needs the server's answer.

export interface OpenBill {
  id: string
  ref: string
  project: string | null
  project_id?: string | null
  bill_date: string
  left: string
  days: number
}
export interface Receivables {
  outstanding: string
  clients: { client_id: string | null; client: string; outstanding: string; unapplied: string; last_received_on: string | null; open_bills: OpenBill[] }[]
}
export interface Payables {
  totals: { payable: string; overdue: string; unbilled: string; advance: string }
  vendors: { id: string; name: string; balance: string; overdue: string; unbilled: string; advance_left: string; bills_open: number }[]
}
export interface MoneyAccount {
  id: string
  name: string
  account_type: string
  status: string
  current_balance: string
}

const read = <T,>(user: string, name: string, path: string) => ({ queryKey: ['money', user, name], staleTime: 30_000, retry: false as const, queryFn: kept(`money:${user}:${name}`, () => get<T>(path)) })
const older = <T,>(user: string, name: string, path: string) => ({ queryKey: ['money', user, name], staleTime: 30_000, retry: false as const, queryFn: () => get<T>(path) })
export const moneyQueries = (user: string) => ({
  collect: read<Receivables>(user, 'collect', '/billing/receivables'),
  pay: read<Payables>(user, 'pay', '/finance/vendors/payables'),
  accounts: read<MoneyAccount[]>(user, 'accounts', '/finance/accounts'),
})

/** MOB-52: a new cash or bank account (the dashboard's own POST /finance/accounts). */
export const addAccount = (key: string, body: { name: string; account_type: 'bank' | 'cash'; opening_balance: string; project_id?: string; site_id?: string; bank_name?: string; account_last4?: string }) =>
  request<MoneyAccount>('POST', '/finance/accounts', { json: body, headers: { 'Idempotency-Key': key } })

/** MOB-53: between two of the company's accounts, such as a site's cash top-up. The key makes a second send safe. */
export const moveMoney = (key: string, body: { from_account_id: string; to_account_id: string; amount: string; occurred_date: string; description: string | null }) =>
  request<{ id: string }>('POST', '/finance/transfers', { json: body, headers: { 'Idempotency-Key': key } })

export interface MoneyMove {
  id: string
  transaction_type: string
  amount: string
  occurred_date: string
  from_account_id: string | null
  to_account_id: string | null
  source_type: string | null
  source_id: string | null
  expense_id: string | null
  vendor_id: string | null
  vendor_name: string | null
  description: string | null
}
/** The first page is kept on the phone for no signal; what is older is read when asked for (MOB-60). */
export const MOVES_PAGE = 50
export const accountMoves = (user: string, id: string, shown = MOVES_PAGE) =>
  shown === MOVES_PAGE ? read<MoneyMove[]>(user, `moves:${id}`, `/finance/accounts/${id}/transactions`) : older<MoneyMove[]>(user, `moves:${id}:${shown}`, `/finance/accounts/${id}/transactions?limit=${shown}`)

// MOB-54: what was spent, one by one, and paying one (or paying back who paid it): the dashboard's own expense routes.
export interface Expense {
  id: string
  project_name: string | null
  site_name: string | null
  category_name: string | null
  vendor_name: string | null
  created_by_name: string | null
  expense_number: string | null
  description: string | null
  occurred_date: string
  amount: string
  paid_amount: string | null
  payment_status: string
}
export interface ExpensePayments {
  amount: string
  left: string
  payment_status: string
  payments: { id: string; amount: string; paid_date: string; status: string; account_name: string; from_advance: boolean }[]
  vendor_advance: { vendor_id: string; vendor: string; left: string; advances: { id: string }[] } | null
}
export const expenseQueries = (user: string) => ({
  list: (from: string, first = true) => (first ? read<Expense[]>(user, 'expenses', `/expenses?date_from=${from}`) : older<Expense[]>(user, `expenses:${from}`, `/expenses?date_from=${from}`)),
  /** However old they are. */
  unpaid: read<Expense[]>(user, 'expenses-unpaid', '/expenses?unpaid=true'),
  one: (id: string) => read<Expense>(user, `expense:${id}`, `/expenses/${id}`),
  payments: (id: string) => read<ExpensePayments>(user, `expense-paid:${id}`, `/expenses/${id}/payments`),
  // Not kept on the phone: the links run out in minutes.
  photos: (id: string) => ({ queryKey: ['money', user, `expense-photos:${id}`], retry: false as const, queryFn: () => get<{ id: string; url: string }[]>(`/expenses/${id}/attachments`) }),
})
/** Still to be paid, by the server's own status ("reimbursable" is owed to the person who paid). */
export const stillOwed = (e: { payment_status: string }) => !['paid', 'reimbursed'].includes(e.payment_status.toLowerCase())
export const payExpense = (key: string, id: string, body: { account_id: string; amount: string; paid_date: string; method: string | null; reference: string | null }) =>
  request<ExpensePayments>('POST', `/expenses/${id}/payments`, { json: body, headers: { 'Idempotency-Key': key } })

// MOB-55: put right by the owner, an admin or accounts. The server refuses a second time, so a lost answer is safe.
export const undoExpensePayment = (id: string, paymentId: string) => request<ExpensePayments>('POST', `/expenses/${id}/payments/${paymentId}/reverse`)
export const undoExpense = (id: string) => request<unknown>('POST', `/expenses/${id}/reverse`, { headers: { 'Idempotency-Key': `app-undo-expense-${id}` } })
export const undoMove = (id: string) => request<unknown>('POST', `/finance/transfers/${id}/reverse`, { headers: { 'Idempotency-Key': `app-undo-move-${id}` } })
// MOB-56: money a client paid, and a payment to a supplier (the bills it paid are open again).
export const undoReceipt = (id: string) => request<unknown>('POST', `/billing/receipts/${id}/cancel`)
export const undoSupplierPayment = (vendorId: string, id: string) => request<unknown>('POST', `/finance/vendors/${vendorId}/payments/${id}/reverse`)
/** The supplier's advances on this bill, oldest first, until it is paid (as the dashboard does). No money moves. */
export async function spendAdvance(id: string, held: NonNullable<ExpensePayments['vendor_advance']>): Promise<void> {
  for (const a of held.advances) {
    await request<unknown>('POST', `/finance/vendors/${held.vendor_id}/payments/${a.id}/apply`, { json: { bill_ids: [id] } })
    if (!(Number((await get<ExpensePayments>(`/expenses/${id}/payments`)).left) > 0)) return
  }
}

/** Who may move money between accounts (may_transfer_money): project managers too. */
export const movesMoney = (role?: string | null) => seesMoney(role) || (role ?? '').toUpperCase() === 'PROJECT_MANAGER'

/** Who the server lets record a client's money (may_manage_money): shown to them only; the server still decides. */
export const seesMoney = (role?: string | null) => ['ADMIN', 'OWNER', 'SUPER_ADMIN', 'FINANCE'].includes((role ?? '').toUpperCase())

/** To the supplier's oldest open bills first; what is over stays with them as an advance (vendors/router.py). */
export const paySupplier = (key: string, vendorId: string, body: { amount: string; paid_date: string; account_id: string; method: string | null; reference: string | null }) =>
  request<{ advance_left: string }>('POST', `/finance/vendors/${vendorId}/payments`, { json: body, headers: { 'Idempotency-Key': key } })

export const recordReceipt = (key: string, body: { kind: 'bill' | 'on_account'; ra_bill_id?: string; project_id?: string; amount: string; received_on: string; account_id: string; method: string | null; reference: string | null }) =>
  request<{ bill_left: string | null }>('POST', '/billing/receipts', { json: body, headers: { 'Idempotency-Key': key } })
