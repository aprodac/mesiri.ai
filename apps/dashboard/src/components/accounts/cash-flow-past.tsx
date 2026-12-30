import * as React from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Building2, ChevronRight, CircleAlert } from 'lucide-react'
import { BooksClosed, ExcelButton, PeriodBar, usePeriod } from '@/components/accounts/books'
import { FlowStrip } from '@/components/accounts/money-kit'
import { DprHeader, PageError } from '@/components/dpr-page'
import { NoteChip } from '@/components/page/page-kit'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/lib/AuthContext'
import { fetchCashFlowStatement, formatDay, mayReadBooks, rupees, type CashFlowSection } from '@/lib/accounts'
import { useScope } from '@/lib/ScopeContext'
import { cn } from '@/lib/utils'

// ACC-18: a past period's cash flow statement (AS 3, direct method), for the CA: what cash came from and went to, by
// operating, investing and financing activities, from the opening to the closing of Cash & bank. Each line opens to its
// ledgers, each ledger to its statement. The company's only. Backend: GET /accounts/cash-flow/statement (and /export).

const tiny = 0.005
const signed = (v: string) => (Number(v) < -tiny ? '−' : '') + rupees(v)
const amount = (v: string) => (Number(v) > tiny ? rupees(v) : '—')

export function CashFlowPast({ tabs }: { tabs: React.ReactNode }) {
  const { me } = useAuth()
  const { scope } = useScope()
  const periodState = usePeriod('fy')
  const { period } = periodState
  const allowed = mayReadBooks(me?.role)
  const q = useQuery({ queryKey: ['accounts', 'cash-flow-statement', period], queryFn: () => fetchCashFlowStatement(period), enabled: allowed })
  if (!allowed) return <BooksClosed />
  if (q.isError) return <PageError message="The cash flow statement could not be loaded." onRetry={() => q.refetch()} back={{ to: '/accounts', label: 'Accounts' }} />
  const d = q.data
  const net = d ? Number(d.net) : 0
  return (
    <div className="mx-auto flex w-full flex-col gap-4 pb-8 sm:px-2">
      <DprHeader
        back={{ to: '/accounts', label: 'Accounts' }}
        crumb="Accounts"
        title="Cash flow"
        action={
          <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
            {tabs}
            <PeriodBar state={periodState} />
            {d && <ExcelButton path="/accounts/cash-flow/statement/export" params={period} name={`cash-flow-${period.date_from}-to-${period.date_to}`} />}
          </div>
        }
      />
      {scope.mode !== 'portfolio' && (
        <div>
          <NoteChip icon={Building2}>The whole company: a project has no bank of its own</NoteChip>
        </div>
      )}
      {!d ? (
        <Skeleton className="h-96 rounded-xl" />
      ) : (
        <>
          <FlowStrip
            items={[
              { label: 'Opening', value: signed(d.opening), tone: 'plain', sub: formatDay(d.date_from) },
              { label: 'Change in cash', value: rupees(d.net), tone: net < -tiny ? 'out' : 'in', op: net < -tiny ? '−' : '+', sub: net < -tiny ? 'more went out than came in' : 'more came in than went out' },
              { label: 'Closing', value: signed(d.closing), tone: 'balance', op: '=', sub: formatDay(d.date_to) },
            ]}
          />
          {!d.agrees && (
            <p className="flex items-center gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              <CircleAlert className="size-4 shrink-0" /> Does not match cash and bank
            </p>
          )}
          <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
            <table className="w-full min-w-[560px] text-sm">
              <thead className="bg-muted text-xs text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 text-left font-medium">Activity</th>
                  <th className="px-3 py-2 text-right font-medium">Received</th>
                  <th className="px-3 py-2 text-right font-medium">Paid</th>
                  <th className="px-3 py-2 text-right font-medium">Net</th>
                </tr>
              </thead>
              {d.sections.map((s) => <Section key={s.code} section={s} />)}
              <tfoot className="border-t-[1.5px] border-foreground/25 bg-muted/30">
                <Total label="Net change in cash and bank" value={d.net} />
                <Total label="Opening cash and bank" value={d.opening} />
                <Total label="Closing cash and bank" value={d.closing} strong />
              </tfoot>
            </table>
          </div>
        </>
      )}
    </div>
  )
}

function Total({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <tr className={cn(strong && 'font-semibold')}>
      <td colSpan={3} className="px-3 py-2">{label}</td>
      <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{signed(value)}</td>
    </tr>
  )
}

function Section({ section }: { section: CashFlowSection }) {
  const [open, setOpen] = React.useState<string | null>(null)
  return (
    <tbody className="border-t">
      <tr className="bg-muted/30 font-semibold">
        <td className="px-3 py-2">{section.name}</td>
        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{amount(section.in)}</td>
        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{amount(section.out)}</td>
        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{signed(section.net)}</td>
      </tr>
      {section.rows.length === 0 && (
        <tr>
          <td colSpan={4} className="px-3 py-2 text-muted-foreground">Nothing in this period</td>
        </tr>
      )}
      {section.rows.map((r) => (
        <React.Fragment key={r.code}>
          <tr className="border-t border-border/60 hover:bg-muted/30">
            <td className="px-3 py-1">
              <button type="button" aria-expanded={open === r.code} onClick={() => setOpen(open === r.code ? null : r.code)} className="flex w-full items-center gap-1.5 py-1 text-left">
                <ChevronRight className={cn('size-3.5 shrink-0 text-muted-foreground transition-transform', open === r.code && 'rotate-90')} aria-hidden /> {r.name}
              </button>
            </td>
            <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-emerald-700 dark:text-emerald-400">{amount(r.in)}</td>
            <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-rose-700 dark:text-rose-400">{amount(r.out)}</td>
            <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{signed(r.net)}</td>
          </tr>
          {open === r.code && r.ledgers.map((x) => (
            <tr key={x.ledger_id} className="text-muted-foreground">
              <td className="py-1.5 pl-9 pr-3"><Link to={`/accounts/ledgers/${x.ledger_id}`} className="hover:underline">{x.name}</Link></td>
              <td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{amount(x.in)}</td>
              <td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{amount(x.out)}</td>
              <td className="whitespace-nowrap px-3 py-1.5 text-right tabular-nums">{signed(x.net)}</td>
            </tr>
          ))}
        </React.Fragment>
      ))}
    </tbody>
  )
}
