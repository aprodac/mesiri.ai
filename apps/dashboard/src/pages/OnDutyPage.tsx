import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MapPin, UserCheck } from 'lucide-react'
import { EmptyState, NoAccess, PageError, PageHeader, Segmented } from '@/components/page/page-kit'
import { Button } from '@/components/ui/button'
import { DatePicker } from '@/components/ui/date-picker'
import { Input } from '@/components/ui/input'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { useIsMobile } from '@/hooks/use-mobile'
import { useAuth } from '@/lib/AuthContext'
import {
  clock, DUTY_ROLES, fetchDutyDay, fetchDutyPerson, fetchDutySettings, fetchDutySites, long, parsePlace, removeDutySite, saveDutySettings,
  saveDutySite, whereWords, type DutyPerson, type DutySettings, type DutySite,
} from '@/lib/duty'
import { appNow } from '@/lib/clock'
import { apiErrorMessage } from '@/lib/logo-upload'
import { usePageTitle } from '@/lib/page-title'
import { useScope } from '@/lib/ScopeContext'
import { useReadOnly } from '@/lib/trial'
import { useUrlState } from '@/lib/url-state'
import { cn } from '@/lib/utils'

// MOB-26 (asked 29 Dec 2026: "Build on-duty mode"): where site engineers were between check-in and check-out in the
// app. What needs a look comes first; a person opens on the right (a sheet on a phone). Plan: docs/plans/on-duty-plan.md.

type View = 'day' | 'setup'
const back = { to: '/today', label: 'Back to Today' }
const localToday = () => appNow().toLocaleDateString('en-CA')

export default function OnDutyPage() {
  const { me } = useAuth()
  usePageTitle('Site engineers')
  const allowed = !!me && DUTY_ROLES.includes((me.role || '').toUpperCase())
  const settings = useQuery({ queryKey: ['duty', 'settings'], queryFn: fetchDutySettings, enabled: allowed })
  const [view, setView] = useUrlState<View>('view', 'day')
  if (me && !allowed) return <NoAccess roles={['Admin', 'Owner', 'Project manager']} />
  return (
    <div className="mx-auto flex w-full flex-col gap-4 pb-8 sm:px-2">
      <PageHeader title="Site engineers" />
      {settings.isError ? <PageError message="Site engineers did not load." onRetry={() => settings.refetch()} back={back} />
        : !settings.data ? <div className="h-60 animate-pulse rounded-xl bg-muted/40" />
        : !settings.data.enabled ? <TurnOn settings={settings.data} />
        : (
          <>
            <Segmented<View> label="View" value={view} guide="duty.views" onChange={setView} options={[{ value: 'day', label: 'Day' }, { value: 'setup', label: 'Setup' }]} />
            {view === 'day' ? <Day /> : <Setup settings={settings.data} />}
          </>
        )}
    </div>
  )
}

function useSaveSettings() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (v: { enabled: boolean; start_by: string }) => saveDutySettings(v.enabled, v.start_by),
    onSuccess: () => client.invalidateQueries({ queryKey: ['duty'] }),
  })
}

function TurnOn({ settings }: { settings: DutySettings }) {
  const save = useSaveSettings()
  const readOnly = useReadOnly()
  return (
    <div data-guide="duty.empty">
      <EmptyState icon={UserCheck} title="On-duty mode is off"
        about={settings.may_change ? 'See when engineers were at the site, and when away.' : 'A company admin can turn it on.'}
        action={settings.may_change ? <Button disabled={readOnly || save.isPending} onClick={() => save.mutate({ enabled: true, start_by: settings.start_by })}>Turn on</Button> : undefined} />
      <Problem error={save.error} />
    </div>
  )
}

const Problem = ({ error }: { error: unknown }) => (error ? <p role="alert" className="mt-2 text-sm text-destructive">{apiErrorMessage(error)}</p> : null)

// ── The day ────────────────────────────────────────────────────────────────

function Day() {
  const { scope } = useScope()
  const isMobile = useIsMobile()
  const projectId = scope.mode === 'project' || scope.mode === 'site' ? scope.projectId : null
  const siteId = scope.mode === 'site' ? scope.siteId : null
  const [date, setDate] = useUrlState<string>('date', localToday())
  const [selected, setSelected] = useUrlState<string>('id', '')
  const day = useQuery({ queryKey: ['duty', 'day', date, projectId, siteId], queryFn: () => fetchDutyDay(date, projectId, siteId), refetchInterval: 60_000 })
  const people = day.data?.people ?? []
  const current = people.find((p) => p.user_id === selected) ?? (isMobile ? undefined : people[0])
  return (
    <>
      <DatePicker value={date} max={localToday()} required onChange={(d) => d && setDate(d)} aria-label="Day" className="w-44" data-guide="duty.date" />
      {day.isError ? <PageError message="The day did not load." onRetry={() => day.refetch()} back={back} />
        : day.isLoading ? <div className="h-60 animate-pulse rounded-xl bg-muted/40" />
        : !people.length ? <div data-guide="duty.empty"><EmptyState icon={UserCheck} title="No site engineers here" about="Add a site engineer to a project first." /></div>
        : (
          <div className="flex flex-col items-start gap-5 lg:flex-row">
            <section aria-label="Site engineers" className="w-full min-w-0 flex-1 overflow-hidden rounded-xl border bg-card" data-guide="duty.list">
              {people.map((p) => <PersonRow key={p.user_id} person={p} selected={current?.user_id === p.user_id} onPick={() => setSelected(p.user_id)} />)}
            </section>
            {!isMobile && current && (
              <aside aria-label={current.name ?? 'Person'} className="sticky top-4 max-h-[calc(100vh-6rem)] w-full shrink-0 overflow-y-auto rounded-xl border bg-card lg:w-[460px]" data-guide="duty.detail">
                <PersonDay userId={current.user_id} date={date} />
              </aside>
            )}
          </div>
        )}
      {isMobile && (
        <Sheet open={!!current} onOpenChange={(o) => !o && setSelected('')}>
          <SheetContent side="bottom" className="max-h-[92vh] gap-0 overflow-y-auto rounded-t-2xl p-0">
            <SheetTitle className="sr-only">{current?.name ?? 'Person'}</SheetTitle>
            {current && <PersonDay userId={current.user_id} date={date} />}
          </SheetContent>
        </Sheet>
      )}
    </>
  )
}

const inOut = (p: DutyPerson) => {
  const [first, last] = [p.shifts[0], p.shifts.at(-1)]
  if (!first || !last) return 'Not checked in'
  return `In ${clock(first.started_at)}${last.ended_at ? ` · Out ${clock(last.ended_at)}` : ''}`
}

function PersonRow({ person: p, selected, onPick }: { person: DutyPerson; selected: boolean; onPick: () => void }) {
  return (
    <button type="button" onClick={onPick} aria-current={selected || undefined}
      className={cn('flex w-full flex-col gap-1 border-b px-3 py-3 text-left transition last:border-b-0 hover:bg-muted/40 sm:px-4', selected && 'bg-yellow-50 shadow-[inset_0_0_0_2px_theme(colors.yellow.300)] dark:bg-yellow-950/40')}>
      <span className="flex items-center justify-between gap-2">
        <span className="font-semibold">{p.name}</span>
        {p.on_duty && <span className="rounded-full border px-2.5 py-0.5 text-xs">On duty</span>}
      </span>
      <span className="text-sm text-muted-foreground tabular-nums">
        {inOut(p)}{p.shifts.length > 0 && ` · at site ${long(p.site_minutes)} of ${long(p.minutes)}`}
      </span>
      {p.flags.map((f, i) => <span key={i} className="text-sm text-destructive">{f.text}</span>)}
    </button>
  )
}

const DOT = { site: 'bg-emerald-600', away: 'bg-destructive', unknown: 'border border-muted-foreground bg-transparent' }

function PersonDay({ userId, date }: { userId: string; date: string }) {
  const q = useQuery({ queryKey: ['duty', 'person', userId, date], queryFn: () => fetchDutyPerson(userId, date), refetchInterval: 60_000 })
  if (q.isError) return <p className="p-4 text-sm text-destructive">{apiErrorMessage(q.error)}</p>
  if (!q.data) return <div className="h-60 animate-pulse bg-muted/40" />
  const p = q.data
  return (
    <div className="flex flex-col gap-4 p-4">
      <h2 className="text-lg font-bold">{p.name}</h2>
      {!p.shifts.length && <p className="text-sm text-muted-foreground">Not checked in.</p>}
      {p.shifts.map((s) => (
        <section key={s.id} className="flex flex-col gap-3">
          <div className="flex justify-between gap-3">
            <div>
              <p className="text-2xl font-bold tabular-nums">{long(s.site_minutes)}</p>
              <p className="text-sm text-muted-foreground">at the site, of {long(s.minutes)}</p>
              <p className="text-sm text-muted-foreground">{s.project_name} · {s.site_name}</p>
              <p className="text-sm tabular-nums">In {clock(s.started_at)}{s.ended_at && ` · Out ${clock(s.ended_at)}`}</p>
            </div>
            {s.photo_url && <a href={s.photo_url} target="_blank" rel="noreferrer"><img src={s.photo_url} alt={`${p.name ?? ''} at check-in`} className="h-32 w-24 rounded-lg object-cover" /></a>}
          </div>
          {s.flags.map((f) => <p key={f.code} className="text-sm text-destructive">{f.text}</p>)}
          <ol className="divide-y border-y">
            {s.spells.map((x) => (
              <li key={x.from} className="flex gap-3 py-2 text-sm">
                <span className={cn('mt-1.5 size-2.5 shrink-0 rounded-full', DOT[x.state])} aria-hidden />
                <span className="flex-1">
                  <span className="font-medium">{whereWords(x)}</span> · {long(x.minutes)}
                  {x.reason && <span className="block">“{x.reason}”</span>}
                </span>
                <span className="text-muted-foreground tabular-nums">{clock(x.from)} – {clock(x.to)}</span>
              </li>
            ))}
          </ol>
          {s.updates.length > 0 && (
            <div className="text-sm">
              <h3 className="font-semibold">Sent from the app</h3>
              {s.updates.map((u, i) => (
                <p key={i} className="tabular-nums">{clock(u.at)} · {u.what} · <span className={u.state === 'away' ? 'text-destructive' : 'text-muted-foreground'}>{whereWords(u)}</span></p>
              ))}
            </div>
          )}
        </section>
      ))}
      {p.sent_off_duty.length > 0 && (
        <div className="text-sm">
          <h3 className="font-semibold">Sent while not checked in</h3>
          {p.sent_off_duty.map((u, i) => <p key={i} className="tabular-nums">{clock(u.at)} · {u.what}</p>)}
        </div>
      )}
      <p className="text-xs text-muted-foreground">Updates sent on WhatsApp carry no location, so they are not here.</p>
    </div>
  )
}

// ── Setup ──────────────────────────────────────────────────────────────────

function Setup({ settings }: { settings: DutySettings }) {
  const save = useSaveSettings()
  const readOnly = useReadOnly()
  const [by, setBy] = React.useState(settings.start_by)
  const sites = useQuery({ queryKey: ['duty', 'sites'], queryFn: fetchDutySites })
  return (
    <div className="flex max-w-2xl flex-col gap-5">
      {settings.may_change && (
        <section className="flex flex-wrap items-end gap-3 rounded-xl border bg-card p-4">
          <label className="flex flex-col gap-1 text-sm font-medium">Check in by
            <Input type="time" value={by} onChange={(e) => setBy(e.target.value)} className="w-36" />
          </label>
          <Button disabled={readOnly || save.isPending || !by || by === settings.start_by} onClick={() => save.mutate({ enabled: true, start_by: by })}>Save</Button>
          <Button variant="outline" className="ml-auto" disabled={readOnly || save.isPending} onClick={() => save.mutate({ enabled: false, start_by: settings.start_by })}>Turn off</Button>
          <Problem error={save.error} />
        </section>
      )}
      <section data-guide="duty.sites">
        <h2 className="font-semibold">Site locations</h2>
        <p className="mb-2 text-sm text-muted-foreground">Paste from Google Maps, or stand there and use the app.</p>
        {sites.isError ? <p className="text-sm text-destructive">{apiErrorMessage(sites.error)}</p> : (
          <ul className="divide-y rounded-xl border bg-card">{(sites.data ?? []).map((s) => <SiteRow key={`${s.site_id}:${s.lat}:${s.lon}:${s.radius_m}`} site={s} readOnly={readOnly} />)}</ul>
        )}
      </section>
    </div>
  )
}

function SiteRow({ site: s, readOnly }: { site: DutySite; readOnly: boolean }) {
  const client = useQueryClient()
  const done = { onSuccess: () => client.invalidateQueries({ queryKey: ['duty', 'sites'] }) }
  const [place, setPlace] = React.useState(s.lat ? `${s.lat}, ${s.lon}` : '')
  const [radius, setRadius] = React.useState(String(s.radius_m ?? 200))
  const spot = parsePlace(place)
  const r = Number(radius)
  const fits = Number.isInteger(r) && r >= 50 && r <= 2000
  const save = useMutation({ mutationFn: () => saveDutySite(s.site_id, spot!.lat, spot!.lon, r), ...done })
  const drop = useMutation({ mutationFn: () => removeDutySite(s.site_id), ...done })
  const same = place === (s.lat ? `${s.lat}, ${s.lon}` : '') && radius === String(s.radius_m ?? 200)
  return (
    <li className="flex flex-col gap-2 p-4">
      <p className="flex items-center gap-1.5 text-sm font-semibold"><MapPin className="size-3.5" />{s.site_name} <span className="font-normal text-muted-foreground">{s.project_name}{!s.lat && ' · not set'}</span></p>
      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label={`Location of ${s.site_name}`} placeholder="10.01590, 76.34190" value={place} onChange={(e) => setPlace(e.target.value)} className="w-56" />
        <span className="flex items-center gap-1.5 text-sm">within <Input aria-label={`Metres around ${s.site_name}`} inputMode="numeric" value={radius} onChange={(e) => setRadius(e.target.value)} className="w-20" /> m</span>
        <Button disabled={readOnly || !spot || !fits || same || save.isPending} onClick={() => save.mutate()}>Save</Button>
        {s.lat && <Button variant="ghost" disabled={readOnly || drop.isPending} onClick={() => drop.mutate()}>Remove</Button>}
      </div>
      {place && !spot && <p className="text-sm text-destructive">Two numbers with a comma, as Google Maps gives them.</p>}
      {!fits && <p className="text-sm text-destructive">Between 50 and 2,000 metres.</p>}
      <Problem error={save.error ?? drop.error} />
    </li>
  )
}
