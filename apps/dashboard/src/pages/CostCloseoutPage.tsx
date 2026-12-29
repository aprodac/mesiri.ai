import * as React from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Boxes, ChevronRight, CircleCheck, Gauge, HandCoins, Hammer, ListChecks, Package, Truck, Wallet } from 'lucide-react'
import { DprHeader, DprSection, PageError } from '@/components/dpr-page'
import { HandoverPackCard } from '@/components/cost/handover-pack'
import { ActionButton } from '@/components/page/action-button'
import { KpiStrip, NoAccess } from '@/components/page/page-kit'
import { ProjectPickList, usePlanningProject } from '@/components/schedule/project-picker'
import { Skeleton } from '@/components/ui/skeleton'
import { useToast } from '@/components/ui/toast-notification'
import { useAuth } from '@/lib/AuthContext'
import { formatQuantity, formatRupees, formatRupeesShort, maySeeBoq } from '@/lib/boq'
import { downloadCloseout, fetchCloseout, type Closeout, type CloseoutItem } from '@/lib/closeout'
import { downloadBlob } from '@/lib/export'
import { apiErrorMessage } from '@/lib/logo-upload'
import { MONEY_PEOPLE } from '@/lib/permissions'
import { usePageTitle } from '@/lib/page-title'
import { cn } from '@/lib/utils'

// CC-14: a project at its end, on one page: what is still open (each opens the page that settles it), budget against
// spent, the client's side, who is still to pay, leftover stock, materials and BOQ lines, and the client's handover
// pack (DOC-07). Every figure is another page's own. Backend: GET /cost/projects/{id}/closeout.

const LINES = 12

function Downloads({ c }: { c: Closeout }) {
  const toast = useToast()
  const [busy, setBusy] = React.useState<'pdf' | 'xlsx' | null>(null)
  const get = async (kind: 'pdf' | 'xlsx') => {
    setBusy(kind)
    try {
      const { blob, filename } = await downloadCloseout(c, kind)
      downloadBlob(filename, blob)
    } catch (err) {
      toast.error('Could not make the file', apiErrorMessage(err))
    } finally {
      setBusy(null)
    }
  }
  return (
    <span className="flex gap-2">
      <ActionButton kind="pdf" disabled={!!busy} onClick={() => get('pdf')}>{busy === 'pdf' ? 'Preparing…' : 'PDF'}</ActionButton>
      <ActionButton kind="export-excel" disabled={!!busy} onClick={() => get('xlsx')}>{busy === 'xlsx' ? 'Preparing…' : 'Excel'}</ActionButton>
    </span>
  )
}

function OpenRow({ x }: { x: CloseoutItem }) {
  return (
    <Link to={x.to} className="group flex items-center gap-3 px-3 py-2.5 text-sm hover:bg-muted/50">
      <span className="min-w-0 flex-1">{x.label}</span>
      <span className="text-right font-semibold tabular-nums">
        {x.count}
        {x.amount !== null && <span className={cn(x.count !== null && 'ml-2 font-normal text-muted-foreground')}>{formatRupees(x.amount)}</span>}
      </span>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
    </Link>
  )
}

/** Name on the left, one or more right-aligned figures; `foot` is the total row. */
function Figures({ head, rows, foot }: { head: string[]; rows: { key: string; cells: React.ReactNode[] }[]; foot?: React.ReactNode[] }) {
  const cell = (c: React.ReactNode, i: number, bold?: boolean) => (
    <td key={i} className={cn('px-3 py-2', i ? 'whitespace-nowrap text-right tabular-nums' : 'text-left', bold && 'font-semibold')}>{c}</td>
  )
  return (
    <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b bg-muted text-xs text-muted-foreground">
            {head.map((h, i) => <th key={i} className={cn('px-3 py-2 font-medium', i ? 'text-right' : 'text-left')}>{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => <tr key={r.key} className="border-t border-border/60 first:border-t-0">{r.cells.map((c, i) => cell(c, i))}</tr>)}
          {foot && <tr className="border-t bg-muted/40">{foot.map((c, i) => cell(c, i, true))}</tr>}
        </tbody>
      </table>
    </div>
  )
}

export default function CostCloseoutPage() {
  usePageTitle('Closeout report')
  const { me } = useAuth()
  const allowed = maySeeBoq(me?.role)
  const projectId = usePlanningProject()
  const [allLines, setAllLines] = React.useState(false)
  const q = useQuery({ queryKey: ['cost', 'closeout', projectId], queryFn: () => fetchCloseout(projectId!), enabled: allowed && !!projectId })

  if (!allowed) return <NoAccess roles={MONEY_PEOPLE} />
  const c = q.data
  const header = (
    <DprHeader
      back={{ to: '/cost', label: 'Overview' }}
      crumb="Cost control"
      title="Closeout report"
      date={projectId ? c?.project.stage_label : 'Pick a project'}
      action={c ? <Downloads c={c} /> : undefined}
    />
  )
  if (!projectId) {
    return (
      <div className="mx-auto flex w-full flex-col gap-4 pb-8 sm:px-2">
        {header}
        <ProjectPickList to={(id) => `/cost/closeout?project=${id}`} empty="No projects yet." />
      </div>
    )
  }
  if (q.isError) return <PageError message="The closeout report could not be loaded." onRetry={() => q.refetch()} back={{ to: '/cost', label: 'Overview' }} />
  if (!c) {
    return (
      <div className="mx-auto flex w-full flex-col gap-4 pb-8 sm:px-2">
        {header}
        <Skeleton className="h-24 rounded-xl" />
        <Skeleton className="h-64 rounded-xl" />
      </div>
    )
  }
  const over = c.budget.difference !== null && Number(c.budget.difference) < 0
  const site = c.left.filter((x) => x.group === 'site')
  const money = c.left.filter((x) => x.group === 'money')
  const lines = allLines ? c.work.lines : c.work.lines.slice(0, LINES)
  return (
    <div className="mx-auto flex w-full flex-col gap-4 pb-8 sm:px-2">
      {header}
      <KpiStrip
        phoneCols={2}
        stats={[
          { label: 'Still open', icon: ListChecks, tone: c.left.length ? 'attention' : 'good', value: c.left.length, hint: c.left.length ? 'to settle' : 'nothing recorded' },
          { label: 'Spent', icon: Wallet, tone: over ? 'bad' : undefined, value: formatRupeesShort(c.budget.spent), hint: c.budget.budget === null ? 'no budget set' : `of ${formatRupeesShort(c.budget.budget)}` },
          { label: 'BOQ lines done', icon: Hammer, value: c.work.finished, of: c.work.count || undefined },
          { label: 'Owed to suppliers', icon: Truck, value: formatRupeesShort(c.suppliers.total) },
        ]}
      />

      <DprSection icon={ListChecks} title="Still open" meta={c.left.length || undefined}>
        <div data-guide="closeout.left" className="grid items-start gap-3 lg:grid-cols-2">
          {c.left.length === 0 && (
            <p className="flex items-center gap-2 rounded-xl border bg-card px-3 py-3 text-sm lg:col-span-2">
              <CircleCheck className="size-4 text-success" aria-hidden /> Nothing recorded is open.
            </p>
          )}
          {([['On site', site], ['Money', money]] as const).map(([name, rows]) => rows.length > 0 && (
            <div key={name} className="overflow-hidden rounded-xl border bg-card shadow-xs">
              <p className="border-b bg-muted px-3 py-2 text-xs font-medium text-muted-foreground">{name}</p>
              <div className="divide-y divide-border/60">{rows.map((x) => <OpenRow key={x.key} x={x} />)}</div>
            </div>
          ))}
        </div>
      </DprSection>

      <div data-guide="closeout.money" className="grid items-start gap-4 lg:grid-cols-2">
        <DprSection icon={Gauge} title="Budget against spent">
          <Figures
            head={['', 'Budget', 'Spent']}
            rows={c.budget.kinds.map((k) => ({ key: k.key, cells: [k.label, formatRupees(k.budget), formatRupees(k.spent)] }))}
            foot={['Total', formatRupees(c.budget.budget), <span key="s" className={cn(over && 'text-destructive')}>{formatRupees(c.budget.spent)}</span>]}
          />
        </DprSection>
        {c.client && (
          <DprSection icon={HandCoins} title="The client" className="lg:border-t-0 lg:pt-0">
            <Figures
              head={['', 'Amount']}
              rows={([
                ['Contract value', c.client.contract_value], ['Variations approved', c.client.variations_approved], ['Billed, before GST', c.client.billed],
                ['Received', c.client.received], ['Still owes', c.client.owed], ['Retention held', c.client.retention_left], ['Work not billed', c.client.not_billed],
              ] as const).map(([k, v]) => ({ key: k, cells: [k, formatRupees(v)] }))}
            />
          </DprSection>
        )}
      </div>

      <HandoverPackCard projectId={c.project.id} projectName={c.project.name} date={c.date} />

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <DprSection icon={Truck} title="Still to pay" meta={c.suppliers.rows.length || undefined}>
          {c.suppliers.rows.length ? (
            <Figures
              head={['Supplier', 'Owed', 'Not billed']}
              rows={c.suppliers.rows.map((s) => ({ key: s.vendor_id, cells: [<Link key="n" to={`/finance/vendors/${s.vendor_id}`} className="hover:underline">{s.name}</Link>, formatRupees(s.balance), formatRupees(s.not_billed)] }))}
              foot={Number(c.suppliers.retention_held) ? ['Retention inside these', formatRupees(c.suppliers.retention_held), ''] : undefined}
            />
          ) : (
            <p className="text-sm text-muted-foreground">Nobody is owed anything.</p>
          )}
        </DprSection>
        <DprSection icon={Package} title="Leftover stock" meta={c.stock.rows.length || undefined} className="lg:border-t-0 lg:pt-0">
          {c.stock.rows.length ? (
            <Figures
              head={['Material', 'On hand', 'Value']}
              rows={c.stock.rows.map((s) => ({ key: s.material_id, cells: [s.material, `${formatQuantity(s.on_hand)} ${s.unit}`, formatRupees(s.value)] }))}
              foot={['Total', '', formatRupees(c.stock.total)]}
            />
          ) : (
            <p className="text-sm text-muted-foreground">No stock left.</p>
          )}
        </DprSection>
      </div>

      {c.materials.length > 0 && (
        <DprSection icon={Boxes} title="Materials against the BOQ" meta={c.materials.length}>
          <Figures
            head={['Material', 'Work needed', 'Received', 'Used', 'Over the work']}
            rows={c.materials.map((m) => ({ key: m.material_id, cells: [
              <span key="n">{m.material} <span className="text-xs text-muted-foreground">{m.unit}</span></span>, formatQuantity(m.should_have_used), formatQuantity(m.received), formatQuantity(m.used),
              <span key="o" className={cn(Number(m.used_over_work) > 0 && 'font-semibold text-destructive')}>{m.used_over_work === null ? '—' : formatQuantity(m.used_over_work)}</span>,
            ] }))}
          />
        </DprSection>
      )}

      <DprSection icon={Hammer} title="BOQ planned against done" meta={`${c.work.finished} of ${c.work.count} done`}>
        {c.work.count ? (
          <>
            <Figures
              head={['Work', 'Planned', 'Done', 'Left']}
              rows={lines.map((l, i) => ({ key: `${i}`, cells: [
                <span key="w"><span className="block">{l.work}</span><span className="block text-xs text-muted-foreground">{l.section}</span></span>,
                `${formatQuantity(l.planned)} ${l.unit}`, formatQuantity(l.done), l.finished ? (l.over_planned ? 'Over the plan' : 'Done') : formatQuantity(l.left),
              ] }))}
            />
            {c.work.count > LINES && (
              <button type="button" onClick={() => setAllLines(!allLines)} className="mt-2 text-sm font-semibold hover:underline">
                {allLines ? 'Show fewer' : `Show all ${c.work.count}`}
              </button>
            )}
          </>
        ) : (
          <p className="text-sm text-muted-foreground">No BOQ yet.</p>
        )}
      </DprSection>
    </div>
  )
}
