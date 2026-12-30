import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownLeft, Lock } from 'lucide-react'
import { DprSection } from '@/components/dpr-page'
import { Hint } from '@/components/hint'
import { Button } from '@/components/ui/button'
import { DatePicker } from '@/components/ui/date-picker'
import { useToast } from '@/components/ui/toast-notification'
import { formatRupees } from '@/lib/boq'
import { apiErrorMessage } from '@/lib/logo-upload'
import { fetchRetention, setDefectsEnd, type RetentionRow, type RetentionState } from '@/lib/receivables'
import { cn } from '@/lib/utils'

// UXA-12: retention clients hold, per project: held on the bills sent, received, left, and when it is due (the day the
// contract's defects period ends, set right in the row). Due first. With no day set, the planned finish plus the
// contract's months is shown as expected, never as due. Backend: GET /billing/retention, PUT /projects/{id}/defects-end.

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })

const LOOK: Record<RetentionState, string> = {
  due: 'bg-destructive/10 text-destructive',
  soon: 'bg-draft-soft text-draft',
  held: 'bg-muted text-muted-foreground',
  no_date: 'bg-muted text-muted-foreground',
  received: 'bg-success/10 text-success',
}

function stateWord(r: RetentionRow): string {
  const d = r.days_to_due ?? 0
  if (r.state === 'received') return 'All received'
  if (r.state === 'no_date') return r.expected_on ? `Expected ${day(r.expected_on)}` : 'No date set'
  if (d === 0) return 'Due today'
  if (d < 0) return `Due ${-d} ${d === -1 ? 'day' : 'days'} ago`
  return `In ${d} ${d === 1 ? 'day' : 'days'}`
}

export function RetentionHeld({ onReceive, projectId }: { onReceive: (projectId: string) => void; projectId?: string }) {
  const toast = useToast()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['billing', 'retention', projectId ?? ''], queryFn: () => fetchRetention(projectId) })
  const save = useMutation({
    mutationFn: ({ id, value }: { id: string; value: string }) => setDefectsEnd(id, value || null),
    onSuccess: () => {
      toast.success('Date saved')
      for (const k of ['billing', 'contract', 'accounts']) qc.invalidateQueries({ queryKey: [k] })
    },
    onError: (err: unknown) => toast.error('Could not save the date', apiErrorMessage(err)),
  })
  if (q.isError) {
    return (
      <DprSection icon={Lock} title="Retention held">
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          Could not be loaded. <Button size="sm" variant="outline" onClick={() => q.refetch()}>Try again</Button>
        </p>
      </DprSection>
    )
  }
  const rows = q.data?.projects ?? []
  if (!rows.length) return null // no bill has held any back
  const due = Number(q.data!.totals.due)
  return (
    <DprSection icon={Lock} title="Retention held" meta={rows.length}>
      <div data-guide="recv.retention" className="overflow-hidden rounded-xl border bg-card shadow-xs">
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-2.5 text-sm">
          <span className="font-semibold tabular-nums">{formatRupees(q.data!.totals.left)} with clients</span>
          {due > 0 && <span className="rounded-full bg-destructive/10 px-2 py-0.5 text-xs font-semibold tabular-nums text-destructive">{formatRupees(q.data!.totals.due)} due now</span>}
        </p>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead>
              <tr className="border-b bg-muted text-xs text-muted-foreground">
                <th className="px-3 py-2 text-left font-medium">Project</th>
                <th className="px-3 py-2 text-right font-medium">Held</th>
                <th className="px-3 py-2 text-right font-medium">Received</th>
                <th className="px-3 py-2 text-right font-medium">Left</th>
                <th className="px-3 py-2 text-left font-medium">
                  <span className="inline-flex items-center gap-1">Defects period ends <Hint term="defects period" /></span>
                </th>
                <th className="px-3 py-2 text-left font-medium">Due</th>
                <th className="w-28 px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.project_id} className="border-t border-border/60 first:border-t-0">
                  <td className="px-3 py-2.5">
                    <span className="block font-medium">{r.project}</span>
                    <span className="block text-xs text-muted-foreground">{r.client ?? 'No client set'}</span>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">{formatRupees(r.held)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums">{formatRupees(r.received)}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-right font-semibold tabular-nums">{formatRupees(r.left)}</td>
                  <td className="px-3 py-2">
                    <DatePicker
                      aria-label={`Defects period ends, ${r.project}`}
                      value={r.due_on ?? ''}
                      placeholder="Set the date"
                      disabled={save.isPending}
                      onChange={(value) => save.mutate({ id: r.project_id, value })}
                      className="max-w-44"
                    />
                  </td>
                  <td className="px-3 py-2.5">
                    <span className={cn('whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium', LOOK[r.state])}>{stateWord(r)}</span>
                  </td>
                  <td className="px-3 py-2 text-right">
                    {Number(r.left) > 0 && (
                      <Button size="sm" variant="outline" className="h-7 gap-1 px-2 text-xs" onClick={() => onReceive(r.project_id)}>
                        <ArrowDownLeft className="size-3.5 text-emerald-600" /> Received
                      </Button>
                    )}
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
