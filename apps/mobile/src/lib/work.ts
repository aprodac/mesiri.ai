import { get, patch, post } from './api'
import { kept } from './kept'

// MOB-18: the site's work, from the dashboard's own routes: the schedule (GET /projects/{id}/schedule), the person's
// tasks (GET /tasks) and the site's open problems (GET /progress/issues).

export type ActivityState = 'late' | 'behind' | 'on_track' | 'not_started' | 'done' | 'unscheduled'

export interface PlanLine {
  id: string
  work: string
  unit: string
  planned_quantity: string
  done_quantity: string
  progress: number | null
}

/** One activity of the schedule (a BOQ section, or a step the office added). Progress is 0–100. */
export interface Activity {
  id: string
  name: string
  site_id: string | null
  start: string | null
  end: string | null
  progress: number | null
  expected: number | null
  state: ActivityState
  days_late: number
  assigned_to: string | null
  issues?: { id: string; what: string; severity: string; since: string | null }[]
  lines: PlanLine[]
}

export interface Schedule {
  today: string
  activities: Activity[]
}

/** Whom a task can be for (GET /tasks/options). The server says who may give one. */
export interface TaskOptions {
  people: { id: string; name: string }[]
  subcontractors: { id: string; name: string }[]
  may_create: boolean
}
export const taskOptionsQuery = (projectId: string) => ({
  queryKey: ['task-options', projectId],
  queryFn: kept(`task-options:${projectId}`, () => get<TaskOptions>('/tasks/options', { project_id: projectId })),
  staleTime: 10 * 60_000,
})

export const scheduleQuery = (projectId: string) => ({
  queryKey: ['schedule', projectId],
  queryFn: kept(`schedule:${projectId}`, () => get<Schedule>(`/projects/${projectId}/schedule`)),
  staleTime: 5 * 60_000,
})

/** The Sunday that ends the week of a day (YYYY-MM-DD). */
export function weekEnd(today: string): string {
  const d = new Date(`${today}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() + ((7 - d.getUTCDay()) % 7))
  return d.toISOString().slice(0, 10)
}

const ORDER: ActivityState[] = ['late', 'behind', 'on_track', 'not_started']

/** What this site works on this week: started or starting by Sunday and not finished, the late ones first.
 * An activity on no site belongs to the whole project, so it shows at every site. */
export function weekPlan(schedule: Schedule | undefined, siteId: string | undefined): Activity[] {
  if (!schedule) return []
  const end = weekEnd(schedule.today)
  return schedule.activities
    .filter((a) => (a.site_id === null || a.site_id === siteId) && ORDER.includes(a.state) && a.start !== null && a.start <= end)
    .sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state) || (a.end ?? '9').localeCompare(b.end ?? '9'))
}

export interface Task {
  id: string
  ref: string
  kind: 'task' | 'snag'
  title: string
  notes: string | null
  status: 'open' | 'doing' | 'blocked' | 'done' | 'cancelled'
  project_id: string
  project_name: string | null
  site_name: string | null
  place_name: string | null
  due_date: string | null
  overdue: boolean
  days_late: number
  blocked_reason: string | null
  created_by_name: string | null
  /** Who it is for: a person, a subcontractor or a team. */
  assigned_to?: string | null
  assignee_user_id?: string | null
}

/** The person's own tasks still to do, over all their sites, late first. */
export const myTasksQuery = {
  queryKey: ['tasks', 'me'],
  queryFn: kept('tasks', () => get<{ items: Task[]; today: string }>('/tasks', { assignee: 'me' })),
}

/** MOB-38: what this person gave to others and is not done yet, late first. */
export const givenTasksQuery = {
  queryKey: ['tasks', 'given'],
  queryFn: kept('tasks:given', () => get<{ items: Task[]; today: string }>('/tasks', { given_by: 'me' })),
}

/** One line of a task's history: given, started, stuck, done, a comment, a photo. */
export interface TaskEvent {
  id: string
  kind: string
  to_status: Task['status'] | null
  text: string | null
  photo_url: string | null
  photo_is_pdf: boolean
  created_at: string
  actor_name: string | null
}

export interface TaskDetail extends Task {
  history: TaskEvent[]
  may: { move: boolean; cancel: boolean; comment: boolean }
}

/** MOB-37: one task with its history and what this person may do with it. */
export const taskQuery = (id: string) => ({ queryKey: ['tasks', id], queryFn: kept(`task:${id}`, () => get<TaskDetail>(`/tasks/${id}`)) })

export const moveTask = (id: string, status: 'doing' | 'blocked' | 'done' | 'cancelled', note?: string) => post<Task>(`/tasks/${id}/status`, { status, note: note || null })

export interface Issue {
  id: string
  issue_type: string
  severity: string
  narrative: string | null
  occurred_at: string
  status: string
}

/** The site's problems still open. The route takes one status at a time, and "seen by the office" is still open. */
export const openIssuesQuery = (projectId: string, siteId: string) => ({
  queryKey: ['issues', siteId],
  queryFn: kept(`issues:${siteId}`, async () => {
    const pages = await Promise.all(
      ['OPEN', 'ACKNOWLEDGED'].map((status) => get<{ items: Issue[] }>('/progress/issues', { project_id: projectId, site_id: siteId, status, limit: 100 })),
    )
    return pages.flatMap((p) => p.items).sort((a, b) => b.occurred_at.localeCompare(a.occurred_at))
  }),
})

export const correctIssue = (id: string, change: { issue_type: string; severity: string; narrative: string }) => patch<Issue>(`/progress/issues/${id}`, change)
/** MOB-39: the office has seen it (it stays open), or closes it without fixing it. */
export const seeIssue = (id: string) => post<unknown>(`/progress/issues/${id}/acknowledge`, {})
export const leaveIssue = (id: string, why: string) => post<unknown>(`/progress/issues/${id}/wont-fix`, { resolution_notes: why })
export const resolveIssue = (id: string, notes: string) => post<unknown>(`/progress/issues/${id}/resolve`, { resolution_notes: notes || null })
