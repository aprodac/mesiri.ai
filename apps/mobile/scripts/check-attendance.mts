// MOB-16: the attendance form's rules (src/lib/attendance.ts) against the way the API counts a day. Run: pnpm check
import assert from 'node:assert/strict'
import { dayRows, heads, lastCrew, linesToSave, newRow, withSaid, type AttendanceLine, type AttendanceReport } from '../src/lib/attendance.ts'

const trade = (t: string, n: number, more: Partial<AttendanceLine> = {}): AttendanceLine => ({ worker_id: null, worker_name: null, trade: t, headcount: n, ...more })
const person = (id: string, name: string, more: Partial<AttendanceLine> = {}): AttendanceLine => ({ worker_id: id, worker_name: name, trade: 'mason', headcount: 1, ...more })
const report = (id: string, day: string, at: string, lines: AttendanceLine[]): AttendanceReport => ({ id, occurred_date: day, created_at: `${day}T${at}:00Z`, lines })
const D = '2026-12-29'
const Y = '2026-12-28'

const cases: Record<string, () => void> = {
  'a later report replaces only the same trades (the API counts 12)': () => {
    const morning = report('a', D, '03:00', [trade('mason', 6), trade('helper', 8), trade('carpenter', 2)])
    const noon = report('b', D, '07:00', [trade('Mason ', 4), trade('helper', 6)])
    const { rows, corrects } = dayRows([noon, morning]) // the list's order is not the order sent
    assert.equal(heads(rows), 12)
    assert.equal(corrects, 'b')
    assert.deepEqual(rows.filter((r) => r.held).map((r) => r.line.trade), ['carpenter'])
  },
  'saving says the whole day again': () => {
    const { rows } = dayRows([report('a', D, '03:00', [trade('mason', 6), trade('carpenter', 2)]), report('b', D, '07:00', [trade('mason', 4, { daily_wage: '900.00' })])])
    const saved = linesToSave(rows.map((r) => (r.line.trade === 'mason' ? { ...r, count: 5 } : r)))
    assert.deepEqual(saved.map((l) => [l.trade, l.headcount, l.daily_wage]), [['carpenter', 2, undefined], ['mason', 5, '900.00']])
  },
  'two contractors of one trade are two rows': () => {
    const { rows } = dayRows([report('a', D, '03:00', [trade('mason', 6, { contractor: 'Ravi' })]), report('b', D, '07:00', [trade('mason', 4)])])
    assert.equal(heads(rows), 10)
  },
  'one report with a trade twice (two works) keeps both': () => {
    assert.equal(heads(dayRows([report('a', D, '03:00', [trade('mason', 6, { activity: 'slab' }), trade('mason', 2, { activity: 'wall' })])]).rows), 8)
  },
  'yesterday brings the crew, not its overtime or work': () => {
    const crew = lastCrew([report('o', '2026-12-26', '03:00', [trade('helper', 9)]), report('y', Y, '03:00', [person('1', 'Ravi', { overtime_hours: '2', daily_wage: 900, remarks: 'late' }), person('2', 'Anu', { attendance_status: 'absent' }), trade('mason', 3, { activity: 'slab' })])], D)
    assert.equal(crew?.date, Y)
    assert.deepEqual(linesToSave(crew!.rows), [
      { worker_id: '1', worker_name: 'Ravi', trade: 'mason', headcount: 1, daily_wage: 900, attendance_status: 'present' },
      { trade: 'mason', headcount: 3, attendance_status: 'present' },
    ])
    assert.equal(heads(crew!.rows), 4)
  },
  'nothing before today: no crew to start from': () => assert.equal(lastCrew([report('a', D, '03:00', [trade('mason', 1)])], D), null),
  'a person taken off another report is said to be not here': () => {
    const { rows } = dayRows([report('a', D, '03:00', [person('1', 'Ravi')]), report('b', D, '07:00', [trade('mason', 4)])])
    const saved = linesToSave(rows.map((r) => (r.line.worker_id ? { ...r, came: 'absent' as const } : r)))
    assert.deepEqual(saved.map((l) => l.attendance_status), ['absent', 'present'])
  },
  'not here stays on the record; never here today is left out; 0 is left out': () => {
    const { rows } = dayRows([report('a', D, '03:00', [person('1', 'Ravi', { attendance_status: 'absent' }), trade('mason', 2)])])
    const more = [...rows, { ...newRow(person('2', 'Anu')), came: 'absent' as const }, { ...newRow(trade('helper', 1)), count: 0 }]
    assert.deepEqual(linesToSave(more).map((l) => l.worker_name ?? l.trade), ['Ravi', 'mason'])
    assert.equal(heads(more), 2)
  },
  'said on top: the same trade takes the new figure, a new one is added, the wage stays': () => {
    const { rows } = dayRows([report('a', D, '03:00', [trade('mason', 6, { daily_wage: 900 }), trade('helper', 8)])])
    const out = withSaid(rows, [trade('mason', 5, { daily_wage: null }), trade('plumber', 1)])
    assert.deepEqual(linesToSave(out).map((l) => [l.trade, l.headcount, l.daily_wage]), [['mason', 5, 900], ['helper', 8, undefined], ['plumber', 1, undefined]])
  },
  'a name matches with or without its register id': () => {
    const { rows } = dayRows([report('a', D, '03:00', [person('1', 'Ravi')])])
    assert.equal(withSaid(rows, [{ worker_id: null, worker_name: ' ravi', trade: 'mason', headcount: 1, attendance_status: 'half_day' }]).length, 1)
  },
}
let bad = 0
for (const [name, run] of Object.entries(cases)) {
  try {
    run()
  } catch (e) {
    bad++
    console.log('FAIL', name, e instanceof Error ? e.message : e)
  }
}
console.log(bad ? `${bad} failed` : `all ${Object.keys(cases).length} attendance cases passed`)
if (bad) process.exit(1)
