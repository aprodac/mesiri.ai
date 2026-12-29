import * as React from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, CircleCheck, TriangleAlert } from 'lucide-react'
import { Skeleton } from '@/components/ui/skeleton'
import { rupees, short } from '@/lib/accounts'
import { KIND_WORD, useCashAhead, type CashAhead } from '@/lib/cash-flow'
import { cn } from '@/lib/utils'

// UXA-10: "will the cash last the next 30 days?" on Accounts home: the answer in words, the cash day by day as one
// line, and what comes in and goes out. The payments behind it are the Cash flow page's (GET /accounts/cash-flow/ahead).

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
const DAY = 86_400_000
const at = (iso: string) => new Date(`${iso}T00:00:00`).getTime()

export function CashAheadCard() {
  const q = useCashAhead()
  if (q.isError) return null // the rest of Accounts home stands without it
  const d = q.data
  if (!d) return <Skeleton className="h-52 rounded-xl" />
  const out = d.kinds.filter((k) => k.side === 'out').sort((a, b) => Number(b.amount) - Number(a.amount))
  return (
    <section data-guide="acc.ahead" className="flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs" aria-label="Cash in the next 30 days">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-[13px] font-semibold">Next {d.days} days</p>
          <Answer d={d} />
        </div>
        <Link to="/accounts/cash-flow" className="inline-flex w-fit items-center gap-1 text-xs font-medium text-primary-ink hover:underline">
          Every payment <ArrowRight className="size-3" />
        </Link>
      </div>
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_260px]">
        <BalanceLine d={d} />
        <dl className="flex flex-col divide-y text-sm">
          <Row label="Cash & bank today" value={rupees(d.opening)} negative={Number(d.opening) < 0} />
          <Row label="Coming in" value={`+ ${rupees(d.in)}`} hint={Number(d.late_in) > 0 ? `${short(d.late_in)} already late` : undefined} />
          <Row label="Going out" value={`− ${rupees(d.out)}`} hint={out.slice(0, 2).map((k) => `${KIND_WORD[k.kind]} ${short(k.amount)}`).join(' · ')} />
          <Row label={`Left on ${day(d.until)}`} value={rupees(d.closing)} negative={Number(d.closing) < 0} strong />
        </dl>
      </div>
    </section>
  )
}

function Answer({ d }: { d: CashAhead }) {
  const s = d.short ?? d.short_if_late_unpaid
  const Icon = s ? TriangleAlert : CircleCheck
  return (
    <p className={cn('mt-0.5 flex items-center gap-1.5 text-base font-semibold', d.short ? 'text-destructive' : s ? 'text-draft' : 'text-success')}>
      <Icon className="size-4 shrink-0" aria-hidden />
      {d.short
        ? d.short.from === d.short.worst_on
          ? `Short ${short(d.short.amount)} on ${day(d.short.from)}`
          : `Runs short from ${day(d.short.from)}: ${short(d.short.amount)} by ${day(d.short.worst_on)}`
        : s
          ? `Lasts only if late clients pay ${short(d.late_in)}`
          : 'Your cash lasts'}
    </p>
  )
}

function Row({ label, value, hint, negative, strong }: { label: string; value: string; hint?: string; negative?: boolean; strong?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-2 py-1.5">
      <dt className={cn('min-w-0', strong ? 'font-semibold' : 'text-muted-foreground')}>
        {label}
        {hint && <span className="block text-[11px] text-muted-foreground">{hint}</span>}
      </dt>
      <dd className={cn('shrink-0 tabular-nums', strong && 'font-semibold', negative && 'text-destructive')}>
        {negative && '−'}
        {value}
      </dd>
    </div>
  )
}

/** The cash after each day, as steps (it moves on the day a payment is due); below zero is shaded. One rupee axis. */
function BalanceLine({ d }: { d: CashAhead }) {
  const [hover, setHover] = React.useState<number | null>(null)
  const start = at(d.as_of)
  const days = Math.max(1, Math.round((at(d.until) - start) / DAY))
  // One balance per day: the last point on or before it.
  const daily = React.useMemo(() => {
    const out: number[] = []
    let p = 0
    for (let i = 0; i <= days; i++) {
      while (p + 1 < d.points.length && at(d.points[p + 1].date) <= start + i * DAY + DAY / 2) p++
      out.push(Number(d.points[p].balance))
    }
    return out
  }, [d.points, days, start])
  const top = Math.max(0, ...daily)
  const bottom = Math.min(0, ...daily)
  const y = (v: number) => ((top - v) / (top - bottom || 1)) * 100
  const x = (i: number) => (i / days) * 100
  const path = daily.map((v, i) => (i === 0 ? `M0,${y(v)}` : `H${x(i)}V${y(v)}`)).join('')
  const iso = (i: number) => new Date(start + i * DAY + DAY / 2)
  const label = (i: number) => iso(i).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
  const low = daily.indexOf(Math.min(...daily))
  const pick = (clientX: number, el: HTMLElement) => {
    const r = el.getBoundingClientRect()
    setHover(Math.min(days, Math.max(0, Math.round(((clientX - r.left) / r.width) * days))))
  }
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <div
        className="relative h-32 touch-pan-y"
        role="img"
        aria-label={`Cash from ${short(d.opening)} today to ${short(d.closing)} on ${day(d.until)}; lowest ${short(d.lowest.balance)} on ${day(d.lowest.date)}`}
        onPointerMove={(e) => pick(e.clientX, e.currentTarget)}
        onPointerDown={(e) => pick(e.clientX, e.currentTarget)}
        onPointerLeave={() => setHover(null)}
      >
        {bottom < 0 && <span className="absolute inset-x-0 bottom-0 bg-destructive/[0.07]" style={{ top: `${y(0)}%` }} aria-hidden />}
        <span className="absolute inset-x-0 border-t border-border" style={{ top: `${y(0)}%` }} aria-hidden />
        <svg className="absolute inset-0 size-full overflow-visible" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
          <path d={path} fill="none" className="stroke-foreground" strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
        </svg>
        <span
          className={cn('absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-card', daily[low] < 0 ? 'bg-destructive' : 'bg-foreground')}
          style={{ left: `${x(low)}%`, top: `${y(daily[low])}%` }}
          aria-hidden
        />
        {hover !== null && (
          <>
            <span className="pointer-events-none absolute inset-y-0 w-px bg-muted-foreground/50" style={{ left: `${x(hover)}%` }} aria-hidden />
            <span
              className={cn('pointer-events-none absolute z-10 w-28 rounded-md border bg-popover px-2 py-1 text-xs shadow-md', y(daily[hover]) < 50 ? 'bottom-1' : 'top-1')}
              style={{ left: `clamp(0px, calc(${x(hover)}% - 3.5rem), calc(100% - 7rem))` }}
            >
              <span className="block text-muted-foreground">{label(hover)}</span>
              <span className={cn('font-semibold tabular-nums', daily[hover] < 0 && 'text-destructive')}>{short(daily[hover])}</span>
            </span>
          </>
        )}
      </div>
      <div className="flex justify-between text-[11px] text-muted-foreground" aria-hidden>
        <span>Today</span>
        <span>Lowest {short(daily[low])}, {low === 0 ? 'today' : label(low)}</span>
        <span>{day(d.until)}</span>
      </div>
    </div>
  )
}
