// MOB-59: the ways to order from a quotation. Run with `npm run check`.
import assert from 'node:assert/strict'
import { waysToOrder } from '../src/lib/quote-ways.ts'

const s = (id: string, status = 'quoted') => ({ rfq_vendor_id: id, vendor_id: `v-${id}`, name: id, status })
const line = (id: string, ...quotes: [string, number][]) => ({ id, material: id, unit: 'bag', quantity: '1', quotes: quotes.map(([rv, amount]) => ({ rfq_vendor_id: rv, lowest: false, amount: String(amount) })) })
const ways = (suppliers: unknown[], lines: unknown[]) => waysToOrder({ suppliers, lines } as never).map((w) => [w.id, w.picks.length, w.total, w.dearer.join()])

// Each item from its cheapest first, then one supplier for all; a dearer item is named.
assert.deepEqual(ways([s('A'), s('B')], [line('cement', ['A', 100], ['B', 120]), line('steel', ['B', 50], ['A', 90])]), [
  ['cheapest', 2, 150, ''],
  ['B', 2, 170, 'cement'],
  ['A', 2, 190, 'steel'],
])
// One supplier cheapest for everything: no split to offer.
assert.deepEqual(ways([s('A'), s('B')], [line('cement', ['A', 100], ['B', 120])]), [['A', 1, 100, ''], ['B', 1, 120, 'cement']])
// Who quoted everything comes before who quoted less, even when dearer.
assert.deepEqual(ways([s('A'), s('B')], [line('cement', ['A', 100], ['B', 120]), line('steel', ['B', 50])]).map((w) => w.slice(0, 2)), [['cheapest', 2], ['B', 2], ['A', 1]])
// Nobody quoted yet, or will not: nothing to order.
assert.deepEqual(ways([s('A', 'invited'), s('B', 'declined')], [line('cement')]), [])
console.log('all 4 quotation cases passed')
