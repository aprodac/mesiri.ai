import * as React from 'react'
import { useQuery } from '@tanstack/react-query'
import { ClipboardCheck, FlaskConical, MapPin, Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { EmptyState, PageError, PageHeader, Segmented } from '@/components/page/page-kit'
import { Pager } from '@/components/page/pager'
import { CheckDetail, StateChip } from '@/components/quality/check-detail'
import { CubeRow, NewCubeDialog } from '@/components/quality/cubes'
import { NewCheckDialog } from '@/components/quality/new-check-dialog'
import { ProjectDot } from '@/components/requests/parts'
import { useIsMobile } from '@/hooks/use-mobile'
import { useAuth } from '@/lib/AuthContext'
import { usePageTitle } from '@/lib/page-title'
import { usePagedUrl } from '@/lib/paging'
import { checkLook, fetchChecks, fetchCubes, type Check, type CheckState, type CubeState } from '@/lib/quality'
import { ago } from '@/lib/requests'
import { useScope } from '@/lib/ScopeContext'
import { CREATE_ROLES } from '@/lib/tasks'
import { useReadOnly } from '@/lib/trial'
import { useUrlState } from '@/lib/url-state'
import { cn } from '@/lib/utils'

// QC-01 (asked 29 Dec 2026: "build quality checks"): checks before the work is covered, and concrete cube tests. What
// needs someone comes first in both lists; a check opens on the right (a sheet on a phone). Snags have their own page,
// the Tasks list for that kind. Plan: docs/plans/quality-plan.md.

type View = 'checks' | 'cubes'

const CHECK_FIRST: Record<CheckState, number> = { not_ok: 0, ready: 1, open: 2, passed: 3 }
const CUBE_FIRST: Record<CubeState, number> = { low: 0, due: 1, early_low: 2, waiting: 3, passed: 4 }

export default function QualityPage() {
  const { scope } = useScope()
  const { me } = useAuth()
  const readOnly = useReadOnly()
  const isMobile = useIsMobile()
  const projectId = scope.mode === 'project' || scope.mode === 'site' ? scope.projectId : null
  const siteId = scope.mode === 'site' ? scope.siteId : null
  const [view, setView] = useUrlState<View>('view', 'checks')
  const [selected, setSelected] = useUrlState<string>('id', '')
  const [creating, setCreating] = React.useState(false)
  usePageTitle('Quality checks')

  const checksQuery = useQuery({ queryKey: ['quality', 'checks', projectId, siteId], queryFn: () => fetchChecks(projectId, siteId) })
  const cubesQuery = useQuery({ queryKey: ['quality', 'cubes', projectId, siteId], queryFn: () => fetchCubes(projectId, siteId) })
  const query = view === 'checks' ? checksQuery : cubesQuery
  const checks = React.useMemo(() => [...(checksQuery.data ?? [])].sort((a, b) => CHECK_FIRST[a.state] - CHECK_FIRST[b.state]), [checksQuery.data])
  const cubes = React.useMemo(() => [...(cubesQuery.data ?? [])].sort((a, b) => CUBE_FIRST[a.state] - CUBE_FIRST[b.state]), [cubesQuery.data])
  const pagedChecks = usePagedUrl(checks)
  const pagedCubes = usePagedUrl(cubes)
  const current = checks.find((c) => c.id === selected) ?? (isMobile ? undefined : pagedChecks.shown[0])
  const canWrite = !!me && CREATE_ROLES.includes((me.role || '').toUpperCase()) && !readOnly
  const isChecks = view === 'checks'
  const empty = isChecks ? checks.length === 0 : cubes.length === 0
  const addLabel = isChecks ? 'New check' : 'Cubes taken'

  return (
    <div className="mx-auto flex w-full flex-col gap-4 pb-24 sm:px-2 md:pb-8">
      <PageHeader title="Quality checks" actions={canWrite && (
        <Button className="hidden gap-2 font-semibold md:inline-flex" data-guide="quality.add" onClick={() => setCreating(true)}><Plus className="size-4" strokeWidth={2.6} /> {addLabel}</Button>
      )} />
      <Segmented<View> label="View" value={view} guide="quality.views" onChange={(v) => { setSelected(''); setView(v) }} options={[
        { value: 'checks', label: 'Checks', count: checksQuery.data?.length },
        { value: 'cubes', label: 'Cube tests', count: cubesQuery.data?.length },
      ]} />

      {query.isError ? <PageError message="Quality checks did not load." onRetry={() => query.refetch()} back={{ to: '/today', label: 'Back to Today' }} />
        : query.isLoading ? <div className="h-60 animate-pulse rounded-xl bg-muted/40" />
        : empty ? (
          <div data-guide="quality.empty">
            <EmptyState icon={isChecks ? ClipboardCheck : FlaskConical} title={isChecks ? 'No checks yet' : 'No cube tests yet'}
              about={isChecks ? 'Check the next slab before it is poured.' : 'Add the cubes on the day of the pour.'}
              action={canWrite ? <Button className="gap-2" onClick={() => setCreating(true)}><Plus className="size-4" /> {addLabel}</Button> : undefined} />
          </div>
        ) : isChecks ? (
          <div className="flex flex-col items-start gap-5 lg:flex-row">
            <div className="w-full min-w-0 flex-1">
              <section aria-label="Checks" className="overflow-hidden rounded-xl border bg-card" data-guide="quality.list">
                {pagedChecks.shown.map((c) => <CheckRow key={c.id} check={c} selected={current?.id === c.id} onPick={() => setSelected(c.id)} />)}
              </section>
              <Pager {...pagedChecks.pager} noun="checks" className="mt-2" />
            </div>
            {!isMobile && current && (
              <aside aria-label="Check" className="sticky top-4 max-h-[calc(100vh-6rem)] w-full shrink-0 overflow-y-auto rounded-xl border bg-card lg:w-[460px]" data-guide="quality.detail">
                <CheckDetail check={current} onGone={() => setSelected('')} />
              </aside>
            )}
          </div>
        ) : (
          <div>
            <ul className="divide-y overflow-hidden rounded-xl border bg-card" data-guide="quality.list">{pagedCubes.shown.map((c) => <CubeRow key={c.id} cube={c} />)}</ul>
            <Pager {...pagedCubes.pager} noun="cube tests" className="mt-2" />
          </div>
        )}

      {isMobile && (
        <Sheet open={isChecks && !!current} onOpenChange={(o) => !o && setSelected('')}>
          <SheetContent side="bottom" className="max-h-[92vh] gap-0 overflow-y-auto rounded-t-2xl p-0">
            <SheetTitle className="sr-only">{current ? current.ref : 'Check'}</SheetTitle>
            {current && <CheckDetail check={current} onGone={() => setSelected('')} inSheet />}
          </SheetContent>
        </Sheet>
      )}
      {canWrite && (
        <Button className="fixed right-4 bottom-5 z-30 h-12 gap-2 rounded-full px-5 font-semibold shadow-lg md:hidden" data-guide="quality.add" onClick={() => setCreating(true)}><Plus className="size-5" strokeWidth={2.6} /> {addLabel}</Button>
      )}
      <NewCheckDialog open={creating && isChecks} onOpenChange={setCreating} scope={scope} onStarted={(c) => setSelected(c.id)} />
      <NewCubeDialog open={creating && !isChecks} onOpenChange={setCreating} scope={scope} />
    </div>
  )
}

function CheckRow({ check: c, selected, onPick }: { check: Check; selected: boolean; onPick: () => void }) {
  return (
    <button type="button" onClick={onPick} aria-current={selected || undefined} data-record-id={c.id}
      className={cn('flex w-full gap-3 border-b px-3 py-3 text-left transition last:border-b-0 hover:bg-muted/40 sm:px-4', selected && 'bg-yellow-50 shadow-[inset_0_0_0_2px_theme(colors.yellow.300)] dark:bg-yellow-950/40')}>
      <span className="mt-0.5 w-9 shrink-0 text-xs font-semibold text-muted-foreground tabular-nums">{c.ref}</span>
      <span className="flex min-w-0 flex-1 flex-col gap-1.5">
        <span className="flex items-start justify-between gap-2">
          <span className="line-clamp-2 min-w-0 font-semibold">{c.title}</span>
          <StateChip look={checkLook(c)} />
        </span>
        <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm text-muted-foreground">
          <span className="inline-flex items-center gap-1.5"><ProjectDot id={c.project_id} />{c.site_name ?? c.project_name}</span>
          {c.place_name && <span className="inline-flex items-center gap-1"><MapPin className="size-3" />{c.place_name}</span>}
          <span className="tabular-nums">{c.ok} of {c.points} OK</span>
          <span>{c.passed_at ? `${c.passed_by_name ?? ''} ${ago(c.passed_at)}` : ago(c.created_at)}</span>
          {c.snags_open > 0 && <span className="font-semibold text-draft">{c.snags_open} snag{c.snags_open > 1 ? 's' : ''}</span>}
        </span>
      </span>
    </button>
  )
}
