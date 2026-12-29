// MOB-16: the attendance form's rules, no screen in here (checked by `pnpm check`).
//
// A day at a site can have several reports (WhatsApp in the morning, the app at noon). The API counts them by one
// rule (backend repositories/workforce.py COUNTED_LINE_SQL): a later report's line replaces an earlier one for the
// same person, or the same trade of the same contractor; everything else adds up. The form opens on what counts now
// and saves ONE report that says the whole day again and corrects the latest one, so the total on the form is the
// total everywhere.

export type Came = 'present' | 'half_day' | 'absent'

export interface AttendanceLine {
  worker_id: string | null
  worker_name: string | null
  trade: string | null
  headcount: number
  daily_wage?: string | number | null
  contractor?: string | null
  activity?: string | null
  attendance_status?: string | null
  overtime_hours?: string | number | null
  remarks?: string | null
}

export interface AttendanceReport {
  id: string
  occurred_date: string
  /** Older servers don't send it: then the reports count in the order given. */
  created_at?: string | null
  lines: AttendanceLine[]
}

/** One row of the form: a trade and how many, or one person and whether they came. */
export interface CrewRow {
  id: string
  line: AttendanceLine
  count: number
  came: Came
  /** From another of today's reports than the one this save corrects: leaving it out would not take it away, so it
   * can go down to 1 (a trade) or be marked not here (a person), never vanish. */
  held: boolean
  /** Already recorded as not here: kept on the record, not dropped. */
  wasAbsent: boolean
}

const norm = (v: string | null | undefined) => (v ?? '').trim().toLowerCase()
export const isPerson = (l: AttendanceLine) => !!l.worker_id || !!norm(l.worker_name)

/** The API's own "same line" rule. */
export function sameLine(a: AttendanceLine, b: AttendanceLine): boolean {
  if (a.worker_id && a.worker_id === b.worker_id) return true
  if (norm(a.worker_name) && norm(a.worker_name) === norm(b.worker_name)) return true
  if (isPerson(a) || isPerson(b)) return false
  return norm(a.contractor) === norm(b.contractor) && norm(a.trade) === norm(b.trade)
}

const cameOf = (l: AttendanceLine): Came => (l.attendance_status === 'half_day' || l.attendance_status === 'absent' ? l.attendance_status : 'present')

const inOrder = (reports: AttendanceReport[]) =>
  reports
    .map((r, i) => ({ r, i, at: r.created_at ? Date.parse(r.created_at) : 0 }))
    .sort((a, b) => a.at - b.at || a.i - b.i)
    .map((x) => x.r)

let seq = 0
export function newRow(line: Partial<AttendanceLine>): CrewRow {
  const full: AttendanceLine = { worker_id: null, worker_name: null, trade: null, headcount: 1, ...line }
  return { id: `row${++seq}`, line: full, count: full.headcount || 1, came: cameOf(full), held: false, wasAbsent: false }
}

/** What counts for a day, as rows, and the report a save corrects (the latest). */
export function dayRows(reports: AttendanceReport[]): { rows: CrewRow[]; corrects: string | null } {
  const sorted = inOrder(reports)
  const last = sorted[sorted.length - 1]
  const rows = sorted.flatMap((r, i) =>
    r.lines
      .filter((l) => !sorted.slice(i + 1).some((later) => later.lines.some((x) => sameLine(l, x))))
      .map((l) => {
        const row = newRow(l)
        return { ...row, held: r !== last, wasAbsent: row.came === 'absent' }
      }),
  )
  return { rows, corrects: last?.id ?? null }
}

/** The last day before ``date`` anything was reported: its crew, to start today from. What was only that day's
 * (overtime, the work they did, remarks) stays behind; the wage and the contractor come along. */
export function lastCrew(reports: AttendanceReport[], date: string): { rows: CrewRow[]; date: string } | null {
  const before = reports.filter((r) => r.occurred_date < date && r.lines.length)
  if (!before.length) return null
  const day = before.reduce((d, r) => (r.occurred_date > d ? r.occurred_date : d), '')
  const rows = dayRows(before.filter((r) => r.occurred_date === day)).rows.map((r) => ({
    ...r,
    line: { ...r.line, overtime_hours: null, activity: null, remarks: null },
    held: false,
    wasAbsent: false,
  }))
  return { rows, date: day }
}

/** What was said, on top of the rows: the same person or trade takes the new figure, the rest is added. */
export function withSaid(rows: CrewRow[], said: AttendanceLine[]): CrewRow[] {
  const out = [...rows]
  const taken = new Set<number>()
  for (const l of said) {
    const row = newRow(l)
    const at = out.findIndex((r, i) => !taken.has(i) && sameLine(r.line, row.line))
    if (at < 0) {
      out.push(row)
      taken.add(out.length - 1)
    } else {
      const old = out[at]
      const heard = Object.fromEntries(Object.entries(l).filter(([, v]) => v !== null && v !== undefined))
      out[at] = { ...old, line: { ...old.line, ...heard }, count: row.count, came: row.came }
      taken.add(at)
    }
  }
  return out
}

/** People on site: half days are people too; not here is not. */
export function heads(rows: CrewRow[]): number {
  return rows.reduce((n, r) => n + (isPerson(r.line) ? (r.came === 'absent' ? 0 : 1) : r.came === 'absent' ? 0 : r.count), 0)
}

/** The lines to save. A trade at 0 and a person never here today are left out; a person taken off a report that
 * stays (``held``), or already recorded as not here, is said to be not here. */
export function linesToSave(rows: CrewRow[]): Record<string, unknown>[] {
  const out: Record<string, unknown>[] = []
  for (const r of rows) {
    const person = isPerson(r.line)
    if (person && r.came === 'absent' && !r.held && !r.wasAbsent) continue
    if (!person && r.count < 1) continue
    const l = r.line
    const line: Record<string, unknown> = {
      worker_id: l.worker_id,
      worker_name: l.worker_name,
      trade: l.trade,
      headcount: person ? 1 : r.count,
      daily_wage: l.daily_wage,
      contractor: l.contractor,
      activity: l.activity,
      attendance_status: r.came,
      overtime_hours: r.came === 'absent' ? null : l.overtime_hours,
      remarks: l.remarks,
    }
    for (const k of Object.keys(line)) if (line[k] === null || line[k] === undefined || line[k] === '') delete line[k]
    out.push(line)
  }
  return out
}

/** The trades a site has, as the API stores them (domains/workforce/workers.py), with the app's words. */
export const TRADES: { id: string; en: string; ml: string }[] = [
  { id: 'mason', en: 'Mason', ml: 'മേസ്തിരി' },
  { id: 'helper', en: 'Helper', ml: 'ഹെൽപ്പർ' },
  { id: 'carpenter', en: 'Carpenter', ml: 'ആശാരി' },
  { id: 'bar_bender', en: 'Bar bender', ml: 'കമ്പി പണിക്കാരൻ' },
  { id: 'electrician', en: 'Electrician', ml: 'ഇലക്ട്രീഷ്യൻ' },
  { id: 'plumber', en: 'Plumber', ml: 'പ്ലംബർ' },
  { id: 'painter', en: 'Painter', ml: 'പെയിന്റർ' },
  { id: 'welder', en: 'Welder', ml: 'വെൽഡർ' },
  { id: 'supervisor', en: 'Supervisor', ml: 'സൂപ്പർവൈസർ' },
  { id: 'operator', en: 'Operator', ml: 'ഓപ്പറേറ്റർ' },
  { id: 'driver', en: 'Driver', ml: 'ഡ്രൈവർ' },
]

export function tradeName(trade: string | null | undefined, lang: 'en' | 'ml'): string {
  const known = TRADES.find((x) => x.id === norm(trade))
  if (known) return known[lang]
  const plain = (trade ?? '').replace(/_/g, ' ').trim()
  return plain ? plain.charAt(0).toUpperCase() + plain.slice(1) : lang === 'ml' ? 'പണിക്കാർ' : 'Workers'
}
