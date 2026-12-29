import { get, post, request } from './api'

// MOB-26: on-duty mode. The shapes mirror backend/src/mesiri/domains/presence/router.py; plan: docs/plans/on-duty-plan.md.

/** The wording of the notice on the check-in screen (i18n `duty.notice*`). Raise it, here and in the API's logic.py,
 *  when what is recorded changes, so everyone is asked again. */
export const NOTICE_VERSION = 1

export type Where = 'site' | 'away' | 'unknown'

export interface Spell {
  state: Where
  from: string
  to: string
  minutes: number
  distance_m: number | null
  at_site_name: string | null
  reason?: string | null
}

export interface Shift {
  id: string
  site_id: string
  site_name: string
  project_name: string
  on_duty: boolean
  started_at: string
  ended_at: string | null
  counted_to: string
  minutes: number
  site_minutes: number
  away_minutes: number
  unknown_minutes: number
  spells: Spell[]
  now: Where | null
  updates: { at: string; what: string | null; state: Where; distance_m: number | null; late: boolean }[]
  flags: Flag[]
  photo_url?: string | null
}

export interface Flag {
  code: string
  text: string
}

export interface PersonDay {
  shifts: Shift[]
  sent_off_duty: { at: string; what: string | null }[]
  flags: Flag[]
  on_duty: boolean
  now: Where | null
  minutes: number
  site_minutes: number
  away_minutes: number
  unknown_minutes: number
}

export interface MyDuty {
  /** The company turned it on, and it is for this person. */
  enabled: boolean
  start_by: string
  notice_version: number
  agreed: boolean
  open_shift: { id: string; site_id: string; project_id: string; started_at: string } | null
  day: PersonDay | null
}

export interface OfficePerson extends PersonDay {
  user_id: string
  name: string | null
}

export interface DutySite {
  site_id: string
  site_name: string
  project_name: string
  lat: string | null
  lon: string | null
  radius_m: number | null
}

export const fetchMyDuty = () => get<MyDuty>('/duty/me')
export const giveReason = (shiftId: string, from: string, reason: string) => post(`/duty/shifts/${shiftId}/reason`, { from, reason })
export const fetchDutySettings = () => get<{ enabled: boolean; start_by: string; may_change: boolean }>('/duty/settings')
export const saveDutySettings = (enabled: boolean, start_by: string) => request('PUT', '/duty/settings', { json: { enabled, start_by } })
export const fetchDutyDay = (date: string) => get<{ date: string; enabled: boolean; start_by: string; people: OfficePerson[] }>('/duty/day', { date })
export const fetchDutyPerson = (userId: string, date: string) => get<OfficePerson>(`/duty/people/${userId}`, { date })
export const fetchDutySites = () => get<{ items: DutySite[] }>('/duty/sites')
export const saveDutySite = (siteId: string, lat: number, lon: number, radius_m: number) => request('PUT', `/duty/sites/${siteId}`, { json: { lat, lon, radius_m } })

/** "850 m", "2.3 km". */
export const far = (m: number) => (m < 1000 ? `${m} m` : `${(m / 1000).toFixed(1)} km`)

/** Who sees the site engineers' days; the API decides, this only hides a link that would be refused. */
export const seesTeam = (role?: string | null) => ['ADMIN', 'OWNER', 'PROJECT_MANAGER'].includes((role ?? '').toUpperCase())
