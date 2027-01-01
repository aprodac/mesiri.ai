// MOB-61: short dates. Run with `npm run check`.
import assert from 'node:assert/strict'
import { shortDate } from '../src/lib/short-date.ts'

const now = Date.parse('2027-01-01T08:00:00Z')
assert.equal(shortDate('2026-12-30', 'en', now), '30 Dec')
assert.equal(shortDate('2027-02-01', 'en', now), '1 Feb')
assert.equal(shortDate('2026-11-27', 'en', now), '27 Nov')
assert.equal(shortDate('2025-11-27', 'en', now), '27 Nov 2025')
assert.match(shortDate('2025-11-27', 'ml', now), /2025/)
console.log('all 5 date cases passed')
