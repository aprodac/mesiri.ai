import {
  fetchAttendanceReportsApi,
  type LabourAttendanceLineItem,
  fetchLabourStatementApi,
  type LabourAttendanceSummaryItem,
  type LabourStatement,
  type LabourStatementType,
} from './api'
import { downloadTextFile, toCsv } from './export'

// Labour page helpers (WEB-22).

/** Every attendance report in the scope and dates (the endpoint pages at
 * 100), newest first, with each report's lines by its id (UX-109: one request
 * per 100 reports, not one per report); `truncated` when there were more than
 * `cap`. */
export async function fetchAllAttendance(
  params: { project_id?: string; site_id?: string; date_from?: string; date_to?: string },
  cap = 1000,
): Promise<{ items: LabourAttendanceSummaryItem[]; lines: Record<string, LabourAttendanceLineItem[]>; truncated: boolean }> {
  const items: LabourAttendanceSummaryItem[] = []
  const lines: Record<string, LabourAttendanceLineItem[]> = {}
  let total = 0
  do {
    const page = await fetchAttendanceReportsApi({ ...params, with_lines: true, limit: 100, offset: items.length })
    items.push(...page.items)
    Object.assign(lines, page.lines)
    total = page.total
    if (page.items.length === 0) break
  } while (items.length < total && items.length < cap)
  items.sort((a, b) => b.occurred_date.localeCompare(a.occurred_date))
  return { items, lines, truncated: items.length < total }
}

/** The four statements the old Labour Reports page offered, now an export. */
export const STATEMENTS: { type: LabourStatementType; label: string; column: string }[] = [
  { type: 'trade_breakdown', label: 'By trade', column: 'Trade' },
  { type: 'subcontractor_ledger', label: 'By contractor', column: 'Contractor' },
  { type: 'daily_attendance', label: 'By day', column: 'Date' },
  { type: 'worker_wages', label: 'By worker', column: 'Worker' },
]

/** Fetches one statement for the scope and dates and downloads it as CSV. */
export async function downloadStatement(
  type: LabourStatementType,
  params: { project_id?: string; site_id?: string; date_from?: string; date_to?: string },
): Promise<LabourStatement> {
  const statement = await fetchLabourStatementApi({ ...params, report_type: type })
  const meta = STATEMENTS.find((s) => s.type === type)!
  // The trade statement's rows are trades already; no second Trade column.
  const withTrade = type !== 'trade_breakdown'
  const csv = toCsv(
    [meta.column, ...(withTrade ? ['Trade'] : []), 'Contractor', 'Man-days', 'Man-days with a wage', 'Days worked', 'First day', 'Last day', 'Reports', 'Average daily wage (INR)', 'Cost (INR)', '% of cost'],
    statement.rows.map((r) => [
      r.title,
      ...(withTrade ? [r.category] : []),
      r.contractor,
      r.man_days,
      r.priced_man_days,
      r.days_worked,
      r.first_date,
      r.last_date,
      r.report_count,
      r.avg_daily_wage,
      r.total_cost,
      r.percentage,
    ]),
  )
  downloadTextFile(`labour-${meta.label.toLowerCase().replace(/\s+/g, '-')}-${rangeName(params.date_from, params.date_to)}.csv`, csv)
  return statement
}

/** "2026-10-01_to_2026-10-31", "from-2026-10-01", or "all-time". */
export function rangeName(from?: string, to?: string): string {
  if (from && to) return `${from}_to_${to}`
  if (from) return `from-${from}`
  if (to) return `to-${to}`
  return 'all-time'
}

/** One attendance line with the report it came from: a row of the labour
 * ledger. */
export interface AttendanceLedgerRow {
  report: LabourAttendanceSummaryItem
  line: LabourAttendanceLineItem
}

/** Every line (trade or named worker) of `reports`, in their order. */
export function attendanceRows(
  reports: LabourAttendanceSummaryItem[],
  lines: Record<string, LabourAttendanceLineItem[]>,
): AttendanceLedgerRow[] {
  return reports.flatMap((report) => (lines[report.id] ?? []).map((line) => ({ report, line })))
}
