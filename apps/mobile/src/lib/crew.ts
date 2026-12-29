import { kept } from './kept'
import { fetchAttendance, fetchWorkers } from './mesiri'

// MOB-16: what the attendance form reads, shared with Today, which loads it while there is signal so the form opens
// on site without it (MOB-07).

const LOOK_BACK_DAYS = 14

export function daysBefore(date: string, days: number): string {
  const d = new Date(`${date}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() - days)
  return d.toISOString().slice(0, 10)
}

/** Today's reports and the last two weeks' (the last crew is in there). */
export const recentAttendance = (projectId: string, siteId: string, date: string) => ({
  queryKey: ['attendance', siteId, date],
  queryFn: kept(`attendance:${siteId}`, () => fetchAttendance(projectId, siteId, daysBefore(date, LOOK_BACK_DAYS), date)),
})

export const registerWorkers = { queryKey: ['workers'], queryFn: kept('workers', fetchWorkers), staleTime: 10 * 60_000 }
