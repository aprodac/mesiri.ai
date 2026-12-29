import { api } from './api'

// MOB-26: site engineers' on-duty days. The shapes mirror backend/src/mesiri/domains/presence/router.py; the check-in
// itself is in the mobile app. Plan: docs/plans/on-duty-plan.md.

export type Where = 'site' | 'away' | 'unknown'
export interface DutyFlag { code: string; text: string }

export interface DutySpell {
  state: Where
  from: string
  to: string
  minutes: number
  distance_m: number | null
  at_site_name: string | null
  reason?: string | null
}

export interface DutyShift {
  id: string
  site_name: string
  project_name: string
  on_duty: boolean
  started_at: string
  ended_at: string | null
  minutes: number
  site_minutes: number
  spells: DutySpell[]
  updates: { at: string; what: string | null; state: Where; distance_m: number | null; late: boolean }[]
  flags: DutyFlag[]
  photo_url?: string | null
}

export interface DutyPerson {
  user_id: string
  name: string | null
  shifts: DutyShift[]
  sent_off_duty: { at: string; what: string | null }[]
  flags: DutyFlag[]
  on_duty: boolean
  now: Where | null
  minutes: number
  site_minutes: number
}

export interface DutySite {
  site_id: string
  site_name: string
  project_name: string
  lat: string | null
  lon: string | null
  radius_m: number | null
}

export interface DutySettings { enabled: boolean; start_by: string; may_change: boolean }

/** Who may open it; the API holds the same rule. */
export const DUTY_ROLES = ['ADMIN', 'OWNER', 'PROJECT_MANAGER']

export const fetchDutySettings = async () => (await api.get<DutySettings>('/duty/settings')).data
export const saveDutySettings = async (enabled: boolean, start_by: string) => (await api.put<DutySettings>('/duty/settings', { enabled, start_by })).data
export const fetchDutyDay = async (date: string, projectId: string | null, siteId: string | null) =>
  (await api.get<{ date: string; people: DutyPerson[] }>('/duty/day', { params: { date, project_id: projectId ?? undefined, site_id: siteId ?? undefined } })).data
export const fetchDutyPerson = async (userId: string, date: string) => (await api.get<DutyPerson>(`/duty/people/${userId}`, { params: { date } })).data
export const fetchDutySites = async () => (await api.get<{ items: DutySite[] }>('/duty/sites')).data.items
export const saveDutySite = (siteId: string, lat: number, lon: number, radius_m: number) => api.put(`/duty/sites/${siteId}`, { lat, lon, radius_m })
export const removeDutySite = (siteId: string) => api.delete(`/duty/sites/${siteId}`)

/** "10.01590, 76.34190", as Google Maps copies it; null when it is not that. */
export function parsePlace(text: string): { lat: number; lon: number } | null {
  const m = /^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$/.exec(text)
  if (!m) return null
  const [lat, lon] = [Number(m[1]), Number(m[2])]
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? { lat, lon } : null
}

export const far = (m: number) => (m < 1000 ? `${m} m` : `${(m / 1000).toFixed(1)} km`)
export const long = (minutes: number) => (minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`)
export const clock = (iso: string) => new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })
export function whereWords(s: { state: Where; distance_m: number | null; at_site_name?: string | null }): string {
  if (s.state === 'away') return s.distance_m === null ? 'Away' : `${far(s.distance_m)} away`
  if (s.state === 'unknown') return 'No location'
  return s.at_site_name ? `At ${s.at_site_name}` : 'At the site'
}
