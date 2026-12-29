import * as React from 'react'
import { AppState } from 'react-native'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from './api'
import { fetchMyDuty, NOTICE_VERSION, type MyDuty } from './duty'
import { useWords } from './i18n'
import { newKey } from './keys'
import { useOutbox, type Sent } from './outbox'
import { useSession, useSite } from './session'
import { getValue, setValue } from './storage'
import { beginShift, endShift, getFix, onShift, sendKept, setPerson, setWorkingSite, type LocalShift } from './tracker'

// MOB-26: the check-in as the screens see it. The phone's own check-in leads (it works with no signal); a fresh answer
// from Mesiri puts it right: ended from another phone, or still open after the app was installed again.

interface Duty {
  /** Null until known. */
  info: MyDuty | null
  shift: LocalShift | null
  checkIn: (photoUri: string | null) => Promise<Sent>
  checkOut: () => Promise<Sent>
}

const Ctx = React.createContext<Duty | null>(null)
const KEPT = 'mesiri_kept:duty'
type Answer = MyDuty & { fresh: boolean; readAt: number }

async function load(): Promise<Answer> {
  const readAt = Date.now()
  try {
    const info = await fetchMyDuty()
    void setValue(KEPT, info)
    return { ...info, fresh: true, readAt }
  } catch (e) {
    const old = e instanceof ApiError && e.status === 0 ? await getValue<MyDuty>(KEPT) : null
    if (old) return { ...old, fresh: false, readAt }
    throw e
  }
}

export function DutyProvider({ children }: { children: React.ReactNode }) {
  const { t } = useWords()
  const { me, state } = useSession()
  const { current, places } = useSite()
  const outbox = useOutbox()
  const client = useQueryClient()
  const query = useQuery({ queryKey: ['duty'], queryFn: load, enabled: state === 'signed_in' && !!me, refetchInterval: 60_000 })
  const info = query.data ?? null
  const [shift, setShift] = React.useState<LocalShift | null>(null)
  const changedAt = React.useRef(0)
  const notice = React.useMemo(() => ({ title: t.duty.noticeTitle, body: t.duty.noticeBody }), [t])
  const userId = me?.user_id ?? ''
  const enabled = info?.enabled

  React.useEffect(() => onShift(setShift), [])
  React.useEffect(() => {
    if (userId && enabled !== undefined) void setPerson(userId, enabled)
  }, [userId, enabled])
  React.useEffect(() => {
    if (info?.fresh) void sendKept() // Mesiri just answered, so there is signal
  }, [info])
  React.useEffect(() => void setWorkingSite(current?.site.id ?? null), [current?.site.id])

  const nameOf = React.useCallback((siteId: string) => places.find((p) => p.site.id === siteId)?.site.name ?? '', [places])
  const waiting = outbox.items.some((x) => x.path?.startsWith('/duty/') && (x.status === 'waiting' || x.status === 'sending'))
  React.useEffect(() => {
    if (!waiting) void client.invalidateQueries({ queryKey: ['duty'] }) // a kept check-in or check-out just went
  }, [waiting, client])
  React.useEffect(() => {
    // Only an answer read after the last tap here, with nothing of ours still on its way, may correct the phone.
    if (!info?.fresh || !info.enabled || waiting || info.readAt < changedAt.current) return
    const open = info.open_shift
    if (open && open.id !== shift?.id) void beginShift({ id: open.id, site_id: open.site_id, site_name: nameOf(open.site_id), started_at: open.started_at }, notice)
    if (!open && shift) void endShift()
  }, [info, waiting, shift, notice, nameOf])

  // The phone may have stopped it (a restart, an app update): started again when the app is open.
  React.useEffect(() => {
    const again = () => {
      if (shift && enabled) void beginShift(shift, notice)
    }
    again()
    const sub = AppState.addEventListener('change', (s) => s === 'active' && again())
    return () => sub.remove()
  }, [shift, enabled, notice])

  const value = React.useMemo<Duty>(
    () => ({
      info,
      // Picked up from Mesiri before the site list loaded: named once it has.
      shift: shift && { ...shift, site_name: shift.site_name || nameOf(shift.site_id) },
      checkIn: async (photoUri) => {
        if (!current) throw new ApiError(t.noSites, 422)
        const id = newKey()
        const fix = await getFix()
        const at = new Date().toISOString()
        const sent = await outbox.saveRecord({
          method: 'POST',
          path: '/duty/in',
          key: id,
          body: { id, site_id: current.site.id, at, fix, notice_version: NOTICE_VERSION },
          photoUri,
          title: t.duty.checkIn,
          place: `${current.project.name} · ${current.site.name}`,
        })
        changedAt.current = Date.now()
        await beginShift({ id, site_id: current.site.id, site_name: current.site.name, started_at: at }, notice)
        void client.invalidateQueries({ queryKey: ['duty'] })
        return sent
      },
      checkOut: async () => {
        if (!shift) return { status: 'answered', answer: null }
        const fix = await getFix()
        const at = new Date().toISOString()
        // The phone stops first: whatever happens to the message, nothing is noted after this tap.
        changedAt.current = Date.now()
        await endShift()
        const sent = await outbox.saveRecord({ method: 'POST', path: `/duty/shifts/${shift.id}/out`, key: newKey(), body: { at, fix }, title: t.duty.checkOut, place: shift.site_name })
        changedAt.current = Date.now()
        void client.invalidateQueries({ queryKey: ['duty'] })
        return sent
      },
    }),
    [info, shift, nameOf, current, outbox, client, notice, t],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useDuty(): Duty {
  const value = React.useContext(Ctx)
  if (!value) throw new Error('useDuty outside DutyProvider')
  return value
}
