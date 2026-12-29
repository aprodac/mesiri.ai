import { AppState, PermissionsAndroid, Platform } from 'react-native'
import * as Location from 'expo-location'
import * as TaskManager from 'expo-task-manager'
import { ApiError, loadToken, post } from './api'
import { newKey } from './keys'
import { getValue, setValue } from './storage'

// MOB-26: what the phone notes between check-in and check-out, and nothing outside it. About every five minutes it
// reads its position and keeps it here until it reaches Mesiri, which turns it into a distance and drops it.
//
// Android: a foreground service the person starts by checking in, with a notice that stays on the screen; it needs
// only "while using the app", never "all the time". It ends at check-out, at sign-out, when the company turns the mode
// off, and by itself after 12 hours. The web build looks only while its tab is open (for checking the screens).

const TASK = 'mesiri-on-duty'
const KEY = 'mesiri_app_duty'
const WEB = Platform.OS === 'web'
const EVERY_MS = Number(process.env.EXPO_PUBLIC_DUTY_EVERY_MS) || 5 * 60_000
const MAX_SHIFT_MS = 12 * 3600_000
const MOST_KEPT = 1000
const BATCH = 200

export interface LocalShift {
  id: string
  site_id: string
  site_name: string
  started_at: string
}

export interface Fix {
  lat: number
  lon: number
  accuracy_m: number | null
  mocked: boolean
}

interface Mark {
  id: string
  kind: 'seen' | 'sent'
  at: string
  shift_id: string | null
  site_id: string | null
  fix: Fix | null
  what?: string
}

interface Kept {
  userId: string
  /** Signed in here, and on-duty mode is on for them. */
  active: boolean
  siteId: string | null
  shift: LocalShift | null
  marks: Mark[]
}

const EMPTY: Kept = { userId: '', active: false, siteId: null, shift: null, marks: [] }
let state: Kept | null = null
let line: Promise<unknown> = Promise.resolve()
const listeners = new Set<(shift: LocalShift | null) => void>()

/** One change at a time: the location task and the screens share this. */
function inTurn<T>(work: () => Promise<T>): Promise<T> {
  const next = line.then(work, work)
  line = next.catch(() => undefined)
  return next
}

async function read(): Promise<Kept> {
  state ??= (await getValue<Kept>(KEY)) ?? EMPTY
  return state
}

async function change(patch: Partial<Kept>): Promise<Kept> {
  const before = await read()
  state = { ...before, ...patch }
  await setValue(KEY, state)
  if (before.shift?.id !== state.shift?.id) listeners.forEach((f) => f(state?.shift ?? null))
  return state
}

export function onShift(listener: (shift: LocalShift | null) => void): () => void {
  listeners.add(listener)
  void read().then((s) => listeners.has(listener) && listener(s.shift))
  return () => void listeners.delete(listener)
}

const over = (shift: LocalShift) => Date.now() - Date.parse(shift.started_at) > MAX_SHIFT_MS

const toFix = (l: Location.LocationObject): Fix => ({
  lat: l.coords.latitude,
  lon: l.coords.longitude,
  accuracy_m: l.coords.accuracy ?? null,
  mocked: !!l.mocked,
})

export async function askLocation(): Promise<boolean> {
  try {
    const now = await Location.getForegroundPermissionsAsync()
    return now.granted || (await Location.requestForegroundPermissionsAsync()).granted
  } catch {
    return false
  }
}

/** The web build would otherwise answer with the first position it ever read. */
const FRESH = { accuracy: Location.Accuracy.High, ...(WEB ? { maximumAge: 0 } : {}) }

/** Where the phone is now, or null when it can't tell in 15 seconds. Never asks for permission. */
export async function getFix(): Promise<Fix | null> {
  try {
    if (!(await Location.getForegroundPermissionsAsync()).granted) return null
    const slow = new Promise<null>((done) => setTimeout(() => done(null), 15_000))
    const found = await Promise.race([Location.getCurrentPositionAsync(FRESH), slow])
    if (found) return toFix(found)
    const last = await Location.getLastKnownPositionAsync({ maxAge: 120_000, requiredAccuracy: 100 })
    return last ? toFix(last) : null
  } catch {
    return null
  }
}

async function flush(): Promise<void> {
  const s = await read()
  if (!s.active || !s.marks.length) return
  try {
    await loadToken()
    const batch = s.marks.slice(0, BATCH)
    const res = await post<{ saved: string[]; dropped: string[]; wait: string[] }>('/duty/marks', { marks: batch })
    const done = new Set([...res.saved, ...res.dropped])
    const left = (await read()).marks.filter((m) => !done.has(m.id))
    await change({ marks: left })
    if (done.size && left.length > res.wait.length) await flush()
  } catch (e) {
    // Turned off for the company: nothing to keep. No signal, or the server busy: next time.
    if (e instanceof ApiError && e.status === 403) await change({ marks: [] })
  }
}

async function keep(mark: Mark): Promise<void> {
  const s = await read()
  await change({ marks: [...s.marks, mark].slice(-MOST_KEPT) })
}

async function seen(fix: Fix, at: number): Promise<void> {
  const s = await read()
  if (!s.active || !s.shift) return stopWatching()
  if (over(s.shift)) {
    await change({ shift: null })
    return stopWatching()
  }
  const last = [...s.marks].reverse().find((m) => m.kind === 'seen')
  // Some phones send more often than asked.
  if (last && at - Date.parse(last.at) < EVERY_MS * 0.8) return flush()
  await keep({ id: newKey(), kind: 'seen', at: new Date(at).toISOString(), shift_id: s.shift.id, site_id: null, fix })
  await flush()
}

if (!WEB) {
  // Defined when the app's code loads, so Android can wake it for the task with no screen open.
  TaskManager.defineTask<{ locations?: Location.LocationObject[] }>(TASK, async ({ data, error }) => {
    const latest = data?.locations?.at(-1)
    if (error || !latest) return
    await inTurn(() => seen(toFix(latest), latest.timestamp))
  })
}

let webTimer: ReturnType<typeof setInterval> | null = null

async function startWatching(notice: { title: string; body: string }): Promise<void> {
  if (WEB) {
    webTimer ??= setInterval(() => void getFix().then((fix) => fix && inTurn(() => seen(fix, Date.now()))), EVERY_MS)
    return
  }
  if (AppState.currentState !== 'active') return // Android starts it only from the screen
  if (!(await Location.getForegroundPermissionsAsync()).granted) return
  if (await Location.hasStartedLocationUpdatesAsync(TASK)) return
  await Location.startLocationUpdatesAsync(TASK, {
    accuracy: Location.Accuracy.High,
    timeInterval: EVERY_MS,
    distanceInterval: 0,
    pausesUpdatesAutomatically: false,
    showsBackgroundLocationIndicator: true,
    foregroundService: { notificationTitle: notice.title, notificationBody: notice.body, notificationColor: '#1e3a6e', killServiceOnDestroy: false },
  })
}

async function stopWatching(): Promise<void> {
  if (webTimer) clearInterval(webTimer)
  webTimer = null
  if (WEB) return
  try {
    if (await Location.hasStartedLocationUpdatesAsync(TASK)) await Location.stopLocationUpdatesAsync(TASK)
  } catch {
    // Never started on this phone.
  }
}

/** Android 13 and later hides the notice unless the person lets the app show one. */
export async function askNotice(): Promise<void> {
  if (Platform.OS !== 'android' || Number(Platform.Version) < 33) return
  await PermissionsAndroid.request('android.permission.POST_NOTIFICATIONS').catch(() => undefined)
}

// ── What the screens call ──────────────────────────────────────────────────

/** Whose phone this is and whether the mode is on for them; another person's leftovers are dropped. */
export const setPerson = (userId: string, active: boolean) =>
  inTurn(async () => {
    const s = await read()
    if (s.userId !== userId) await change({ ...EMPTY, userId, active })
    else if (s.active !== active) await change({ active })
    if (!active || !(await read()).shift) await stopWatching()
    await flush()
  })

export const setWorkingSite = (siteId: string | null) =>
  inTurn(async () => {
    if ((await read()).siteId !== siteId) await change({ siteId })
  })

export const beginShift = (shift: LocalShift, notice: { title: string; body: string }) =>
  inTurn(async () => {
    if (over(shift)) return
    if ((await read()).shift?.id !== shift.id) await change({ shift })
    // A phone that refuses the service still has a check-in; the office sees "no location".
    await startWatching(notice).catch(() => undefined)
  })

export const endShift = () =>
  inTurn(async () => {
    await change({ shift: null })
    await stopWatching()
    await flush()
  })

/** What is kept goes when there is signal again, also after check-out. */
export const sendKept = () => inTurn(flush)

/** Signing out: nothing more is noted on this phone. */
export const forgetDuty = () =>
  inTurn(async () => {
    await flush()
    await change(EMPTY)
    await stopWatching()
  })

/** An update went from this phone: where from, while on duty; only that it was sent, when not. */
export async function stampSent(what: string): Promise<void> {
  const s = await read()
  if (!s.active) return
  const at = new Date().toISOString()
  const shift = s.shift && !over(s.shift) ? s.shift : null
  const fix = shift ? await getFix() : null
  await inTurn(async () => {
    await keep({ id: newKey(), kind: 'sent', at, shift_id: shift?.id ?? null, site_id: shift?.site_id ?? s.siteId, fix, what: what.slice(0, 120) })
    await flush()
  })
}
