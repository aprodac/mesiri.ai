import type { Quotation, QuoteCell, QuoteLine, QuoteSupplier } from './quotes'

// MOB-59: the ways to order from a quotation, no screen in here (checked by `npm run check`).

export interface Way {
  id: string
  supplier: QuoteSupplier | null
  picks: { line: QuoteLine; cell: QuoteCell; supplier: QuoteSupplier }[]
  total: number
  /** Items somebody else quotes cheaper: the server asks why. */
  dearer: string[]
}

/** The ways to order: all from one supplier (who quoted), and each item from its cheapest when that is not the same. */
export function waysToOrder(q: Quotation): Way[] {
  const by = new Map(q.suppliers.map((s) => [s.rfq_vendor_id, s]))
  const way = (id: string, supplier: QuoteSupplier | null, pick: (l: QuoteLine) => QuoteCell | undefined): Way => {
    const picks = q.lines.flatMap((line) => {
      const cell = pick(line)
      const from = cell && by.get(cell.rfq_vendor_id)
      return cell && from ? [{ line, cell, supplier: from }] : []
    })
    return { id, supplier, picks, total: picks.reduce((n, p) => n + (Number(p.cell.amount) || 0), 0), dearer: picks.filter((p) => p.line.quotes[0] !== p.cell).map((p) => p.line.material) }
  }
  const single = q.suppliers
    .filter((s) => s.status === 'quoted')
    .map((s) => way(s.rfq_vendor_id, s, (l) => l.quotes.find((c) => c.rfq_vendor_id === s.rfq_vendor_id)))
    .filter((w) => w.picks.length)
    .sort((a, b) => b.picks.length - a.picks.length || a.total - b.total)
  const best = way('cheapest', null, (l) => l.quotes[0])
  return new Set(best.picks.map((p) => p.supplier.rfq_vendor_id)).size > 1 ? [best, ...single] : single
}
