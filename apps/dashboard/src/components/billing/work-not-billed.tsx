import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Hammer } from 'lucide-react'
import { DprSection } from '@/components/dpr-page'
import { Hint } from '@/components/hint'
import { Button } from '@/components/ui/button'
import { billDay, fetchToBill, notBilledRows } from '@/lib/billing'
import { formatRupees } from '@/lib/boq'

// UXA-11: work done the client has not been asked to pay for, per project, most first: measured and on no bill yet,
// and on a draft bill nobody has sent. At the BOQ's client rates, before retention, advance recovery and GST. A row
// opens the project's RA bills, or the draft itself. Backend: GET /billing/to-bill.

export function WorkNotBilled({ projectId }: { projectId?: string }) {
  const q = useQuery({ queryKey: ['billing', 'to-bill', projectId ?? ''], queryFn: () => fetchToBill(projectId) })
  if (q.isError) {
    return (
      <DprSection icon={Hammer} title="Work not billed">
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          Could not be loaded. <Button size="sm" variant="outline" onClick={() => q.refetch()}>Try again</Button>
        </p>
      </DprSection>
    )
  }
  const rows = notBilledRows(q.data)
  if (!rows.length) return null // everything measured is on a bill that was sent
  const total = rows.reduce((t, r) => t + r.total, 0)
  return (
    <DprSection icon={Hammer} title="Work not billed" meta={rows.length}>
      <div data-guide="recv.unbilled" className="overflow-hidden rounded-xl border bg-card shadow-xs">
        <p className="flex items-center gap-1.5 border-b px-3 py-2.5 text-sm font-semibold tabular-nums">
          {formatRupees(String(total))} to ask for
          <Hint title="Work not billed" text="Work measured on site, at the BOQ's client rates. Before retention, advance and GST." />
        </p>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-sm">
            <thead>
              <tr className="border-b bg-muted text-xs text-muted-foreground">
                <th className="px-3 py-2 text-left font-medium">Project</th>
                <th className="px-3 py-2 text-left font-medium">Last bill sent</th>
                <th className="px-3 py-2 text-right font-medium">On no bill</th>
                <th className="px-3 py-2 text-right font-medium">On a draft</th>
                <th className="px-3 py-2 text-right font-medium">Not billed</th>
                <th className="w-36 px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.project_id} className="border-t border-border/60 first:border-t-0">
                  <td className="px-3 py-2.5 font-medium">{r.project}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 tabular-nums text-muted-foreground">{r.last_billed_on ? billDay(r.last_billed_on) : 'None yet'}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">{r.open > 0 ? formatRupees(String(r.open)) : '—'}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">
                    {r.draft > 0 ? formatRupees(String(r.draft)) : '—'}
                    {r.draft_ref && <span className="block text-xs text-muted-foreground">{r.draft_ref}</span>}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-semibold tabular-nums text-draft">{formatRupees(String(r.total))}</td>
                  <td className="px-3 py-2 text-right">
                    <Button asChild size="sm" variant="outline" className="h-7 gap-1 px-2 text-xs">
                      <Link to={r.to}>{r.draft_ref ? 'Send the draft' : 'Raise RA bill'} <ArrowRight className="size-3.5" aria-hidden /></Link>
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </DprSection>
  )
}
