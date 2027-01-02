// The typed-day reader against the ways people write a day. Run: pnpm check
import { dayTyped } from '../src/lib/numbers.ts'
let bad = 0
const days: [string, string | null][] = [
  ['3/12/2027', '2027-12-03'], ['03-12-27', '2027-12-03'], ['3.2.2028', '2028-02-03'], ['29/2/2028', '2028-02-29'],
  ['31/2/2027', null], ['12/31/2027', null], ['next week', null], ['', null],
]
for (const [w, want] of days) { const got = dayTyped(w); if (got !== want) { bad++; console.log('FAIL', w, got, want) } }
console.log(bad ? `${bad} failed` : `all ${days.length} passed`)
if (bad) process.exit(1)
