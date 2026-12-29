import * as React from 'react'
import { Link } from 'react-router-dom'
import { ChevronRight, TriangleAlert } from 'lucide-react'
import { DprSection } from '@/components/dpr-page'
import { Hint } from '@/components/hint'
import type { OverLine, PortfolioRow } from '@/lib/cost'
import { compact } from '@/lib/expenses'
import { cn } from '@/lib/utils'

// CC-23: the BOQ lines whose labour is past its budget, or heading 10% past it, over every project shown, worst first.
// The same list WhatsApp tells the owner about once in the evening (backend domains/costing/alerts.py).

const PAST = 3
const SHOWN = 4

export function OverLines({ projects }: { projects: PortfolioRow[] }) {
  const [all, setAll] = React.useState(false)
  const rows = projects
    .flatMap((p) => (p.over_lines ?? []).map((l: OverLine) => ({ ...l, project_id: p.project_id, project: p.name })))
    .sort((a, b) => b.level - a.level || Number(b.over) - Number(a.over))
  if (!rows.length) return null
  return (
    <DprSection icon={TriangleAlert} title="Labour over budget" meta={rows.length}>
      <div className="overflow-hidden rounded-xl border bg-card" data-guide="cost.over">
        <ul className="divide-y">
          {(all ? rows : rows.slice(0, SHOWN)).map((l) => (
            <li key={l.key}>
              <Link to={`/cost/budget?project=${l.project_id}`} className="group flex items-center gap-3 px-3 py-2.5 text-sm hover:bg-muted/30">
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate font-medium">{l.work}</span>
                  <span className="truncate text-xs text-muted-foreground tabular-nums">
                    {projects.length > 1 && `${l.project} · `}{compact(Number(l.spent))} of {compact(Number(l.budget))} spent{l.percent_done !== null && ` · ${l.percent_done}% done`}
                  </span>
                </span>
                <span className={cn('shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold whitespace-nowrap tabular-nums', l.level === PAST ? 'bg-destructive/10 text-destructive' : 'bg-draft-soft text-draft')}>
                  {l.level === PAST ? 'Past budget' : `Heading ${compact(Number(l.over))} over`}
                </span>
                <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
        <p className="flex items-center gap-1.5 border-t px-3 py-2 text-xs text-muted-foreground">
          Told once on WhatsApp
          <Hint title="Over-budget alerts" text="In the evening, when a project or a line's labour crosses its budget. Again only if it gets worse, or after 30 days." />
          {rows.length > SHOWN && (
            <button type="button" className="ml-auto font-medium text-foreground hover:underline" onClick={() => setAll((a) => !a)}>
              {all ? 'Show fewer' : `Show all ${rows.length}`}
            </button>
          )}
        </p>
      </div>
    </DprSection>
  )
}
