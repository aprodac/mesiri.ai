import * as React from 'react'
import { useQuery } from '@tanstack/react-query'
import { ListChecks, MapPin, Plus, Search, User } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { EmptyState, PageError, PageHeader } from '@/components/page/page-kit'
import { Avatar, FilterPill, ProjectDot, WhatsAppMark, type FilterOption } from '@/components/requests/parts'
import { NewTaskDialog } from '@/components/tasks/new-task-dialog'
import { LineProgress, SnagChip, StatusChip, TaskDetail } from '@/components/tasks/task-detail'
import { useIsMobile } from '@/hooks/use-mobile'
import { useAuth } from '@/lib/AuthContext'
import { usePageTitle } from '@/lib/page-title'
import { swatch } from '@/lib/requests'
import { useScope } from '@/lib/ScopeContext'
import { CREATE_ROLES, dueWords, fetchTasks, PRIORITY_LABEL, type Task, type TaskKind } from '@/lib/tasks'
import { useReadOnly } from '@/lib/trial'
import { useUrlState } from '@/lib/url-state'
import { cn } from '@/lib/utils'
import { appNow } from '@/lib/clock'
import { Pager } from '@/components/page/pager'
import { usePagedUrl } from '@/lib/paging'

// TSK-02: the Tasks module. Four views by ?view= (the sidebar links to each): given to me, all open, overdue, done.
// A list on the left (late first, then by due day), the chosen task on the right (a sheet on a phone). The API
// sorts and decides who sees what (site scope, BE-42); this page only filters what came back.

type View = 'mine' | 'all' | 'overdue' | 'done'

const VIEWS: { value: View; label: string }[] = [
  { value: 'mine', label: 'My tasks' },
  { value: 'all', label: 'All open' },
  { value: 'overdue', label: 'Overdue' },
  { value: 'done', label: 'Done' },
]

// QC-01: the snag list is this page for tasks of the kind "snag", room by room (/site/snags).
const SNAG_VIEWS: typeof VIEWS = [
  { value: 'all', label: 'To fix' },
  { value: 'mine', label: 'Given to me' },
  { value: 'overdue', label: 'Late' },
  { value: 'done', label: 'Fixed' },
]

const QUERY: Record<View, { assignee?: string; status?: string; due?: 'overdue' }> = {
  mine: { assignee: 'me' },
  all: {},
  overdue: { due: 'overdue' },
  done: { status: 'done' },
}

export default function TasksPage({ kind }: { kind?: TaskKind }) {
  const snags = kind === 'snag'
  const views = snags ? SNAG_VIEWS : VIEWS
  const { scope } = useScope()
  const { me } = useAuth()
  const readOnly = useReadOnly()
  const isMobile = useIsMobile()
  const projectId = scope.mode === 'project' || scope.mode === 'site' ? scope.projectId : null
  const siteId = scope.mode === 'site' ? scope.siteId : null

  const [view, setView] = useUrlState<View>('view', snags ? 'all' : 'mine')
  const [site, setSite] = useUrlState<string>('at', '')
  const [person, setPerson] = useUrlState<string>('who', '')
  const [place, setPlace] = useUrlState<string>('place', '')
  const [selected, setSelected] = useUrlState<string>('id', '')
  const [search, setSearch] = React.useState('')
  const [creating, setCreating] = React.useState(false)
  usePageTitle(snags ? 'Snag list' : VIEWS.find((v) => v.value === view)?.label ?? 'Tasks')

  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['tasks', 'list', kind ?? 'any', view, projectId, siteId],
    queryFn: () => fetchTasks({ project_id: projectId, site_id: siteId, kind, ...QUERY[view] }),
    refetchInterval: 60_000,
  })
  const all = React.useMemo(() => data?.items ?? [], [data])
  const today = data?.today ?? appNow().toISOString().slice(0, 10)

  // Two projects can both have a "Bedroom 1": the project's name goes first when more than one is shown.
  const manyProjects = React.useMemo(() => new Set(all.map((t) => t.project_id)).size > 1, [all])
  const heading = React.useCallback((t: Task) => (manyProjects ? `${t.project_name} › ${roomOf(t)}` : roomOf(t)), [manyProjects])
  const list = React.useMemo(() => {
    const fits = all.filter((t) => {
    if (place && (t.place_id ?? NO_PLACE) !== place) return false
    if (site && t.site_id !== site) return false
    if (person && (t.assignee_user_id ?? t.assignee_vendor_id ?? '') !== person) return false
    if (search) {
      const q = search.toLowerCase()
      if (!`${t.ref} ${t.title} ${t.assigned_to ?? ''}`.toLowerCase().includes(q)) return false
    }
    return true
    })
    // Room by room; the API's own order (late first) inside each room.
    return snags ? [...fits].sort((a, b) => heading(a).localeCompare(heading(b), 'en', { numeric: true })) : fits
  }, [all, site, person, place, search, snags, heading])
  // UX-37: numbered pages, kept in the address.
  const pagedList = usePagedUrl(list)

  const options = React.useMemo(() => {
    const unique = <T,>(items: T[], key: (t: T) => string) => [...new Map(items.map((t) => [key(t), t])).values()]
    const sites: FilterOption[] = unique(all.filter((t) => t.site_id), (t) => t.site_id!).map((t) => ({
      value: t.site_id!, label: `${t.project_name} › ${t.site_name}`, swatch: swatch(t.project_id), count: all.filter((x) => x.site_id === t.site_id).length,
    }))
    const people: FilterOption[] = unique(all.filter((t) => t.assignee_user_id || t.assignee_vendor_id), (t) => (t.assignee_user_id ?? t.assignee_vendor_id)!).map((t) => {
      const id = (t.assignee_user_id ?? t.assignee_vendor_id)!
      return { value: id, label: t.assigned_to ?? 'Someone', avatar: { id, name: t.assigned_to ?? '?' }, count: all.filter((x) => (x.assignee_user_id ?? x.assignee_vendor_id) === id).length }
    })
    const places: FilterOption[] = snags ? unique(all, (t) => t.place_id ?? NO_PLACE).map((t) => ({
      value: t.place_id ?? NO_PLACE, label: t.place_id ? heading(t) : 'No room said', count: all.filter((x) => (x.place_id ?? NO_PLACE) === (t.place_id ?? NO_PLACE)).length,
    })) : []
    return { sites, people, places }
  }, [all, snags, heading])

  const current = list.find((t) => t.id === selected) ?? (isMobile ? undefined : list[0])
  const canCreate = !!me && CREATE_ROLES.includes((me.role || '').toUpperCase()) && !readOnly
  const late = all.filter((t) => t.overdue).length

  return (
    <div className="mx-auto flex w-full flex-col gap-4 pb-24 sm:px-2 md:pb-8">
      <PageHeader
        title={snags ? 'Snag list' : 'Tasks'}
        actions={canCreate && (
          <Button className="hidden gap-2 font-semibold md:inline-flex" data-guide="tasks.add" onClick={() => setCreating(true)}>
            <Plus className="size-4" strokeWidth={2.6} /> {snags ? 'New snag' : 'New task'}
          </Button>
        )}
      />

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div role="tablist" aria-label="View" className="flex max-w-full gap-0.5 overflow-x-auto rounded-xl bg-muted p-1" data-guide="tasks.views">
          {views.map((v) => {
            const on = view === v.value
            return (
              <button
                key={v.value}
                role="tab"
                type="button"
                aria-selected={on}
                onClick={() => { setSelected(''); setView(v.value) }}
                className={cn('inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-3 text-sm whitespace-nowrap', on ? 'bg-background font-semibold shadow-sm' : 'text-foreground/75 hover:text-foreground')}
              >
                {v.label}
                {on && <span className="rounded-full bg-foreground px-1.5 text-[11px] font-semibold text-background tabular-nums">{all.length}</span>}
              </button>
            )
          })}
        </div>
        <div className="flex flex-wrap items-center gap-2" data-guide="tasks.filters">
          {!siteId && options.sites.length > 1 && <FilterPill icon={MapPin} label="Site" allLabel="All sites" value={site} options={options.sites} onChange={setSite} />}
          {snags && options.places.length > 1 && <FilterPill icon={MapPin} label="Room" allLabel="All rooms" value={place} options={options.places} onChange={setPlace} />}
          {view !== 'mine' && <FilterPill icon={User} label="For" allLabel="Anyone" value={person} options={options.people} onChange={setPerson} />}
          <label className="flex h-9 items-center gap-2 rounded-lg border bg-background px-2.5">
            <Search className="size-4 text-muted-foreground" />
            <span className="sr-only">Search {snags ? 'snags' : 'tasks'}</span>
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search" className="w-24 bg-transparent text-sm outline-none sm:w-32" />
          </label>
        </div>
      </div>

      {view !== 'overdue' && view !== 'done' && late > 0 && (
        <button type="button" onClick={() => setView('overdue')} className="w-fit rounded-lg bg-destructive/10 px-3 py-1.5 text-sm font-semibold text-destructive">
          {late} late — see them
        </button>
      )}

      {isError ? <PageError message={snags ? 'Snags did not load.' : 'Tasks did not load.'} onRetry={() => refetch()} back={{ to: '/today', label: 'Back to Today' }} /> : (
        <div className="flex flex-col items-start gap-5 lg:flex-row">
          <div className="w-full min-w-0 flex-1">
          <section aria-label="Tasks" className="w-full min-w-0 flex-1 overflow-hidden rounded-xl border empty:hidden" data-guide={isLoading ? undefined : list.length ? 'tasks.list' : 'tasks.empty'}>
            {isLoading && [0, 1, 2, 3].map((i) => <div key={i} className="h-20 animate-pulse border-b bg-muted/40" />)}
            {!isLoading && list.length === 0 && (
              <EmptyState
                className="m-3 border-0"
                icon={ListChecks}
                title={all.length ? `No ${snags ? 'snags' : 'tasks'} with these filters` : snags ? SNAG_EMPTY[view] : EMPTY[view].title}
                about={all.length ? 'Clear a filter to see more.' : EMPTY[view].about || undefined}
                action={canCreate && !all.length && view !== 'done' ? <Button className="gap-2" onClick={() => setCreating(true)}><Plus className="size-4" /> {snags ? 'New snag' : 'New task'}</Button> : undefined}
              />
            )}
            {pagedList.shown.map((t, i) => (
              <React.Fragment key={t.id}>
                {snags && (i === 0 || heading(pagedList.shown[i - 1]) !== heading(t)) && (
                  <h2 className="border-b bg-muted/50 px-3 py-1.5 text-xs font-semibold text-muted-foreground sm:px-4">{heading(t)}</h2>
                )}
                <TaskRow task={t} today={today} selected={current?.id === t.id} onPick={() => setSelected(t.id)} chip={!snags} />
              </React.Fragment>
            ))}
          </section>
            <Pager {...pagedList.pager} noun={snags ? 'snags' : 'tasks'} className="mt-2" />
          </div>

          {!isMobile && current && (
            <aside aria-label="Task detail" className="sticky top-4 w-full shrink-0 overflow-hidden rounded-xl border lg:w-[420px]" data-guide="tasks.detail">
              <TaskDetail task={current} today={today} />
            </aside>
          )}
        </div>
      )}

      {isMobile && (
        <Sheet open={!!current} onOpenChange={(o) => !o && setSelected('')}>
          <SheetContent side="bottom" className="max-h-[92vh] gap-0 overflow-y-auto rounded-t-2xl p-0">
            <SheetTitle className="sr-only">{current ? current.ref : 'Task'}</SheetTitle>
            {current && <TaskDetail task={current} today={today} inSheet />}
          </SheetContent>
        </Sheet>
      )}

      {canCreate && (
        <Button className="fixed right-4 bottom-5 z-30 h-12 gap-2 rounded-full px-5 font-semibold shadow-lg md:hidden" data-guide="tasks.add" onClick={() => setCreating(true)}>
          <Plus className="size-5" strokeWidth={2.6} /> {snags ? 'Snag' : 'Task'}
        </Button>
      )}
      <NewTaskDialog open={creating} onOpenChange={setCreating} scope={scope} kind={kind} />
    </div>
  )
}

const NO_PLACE = 'none'

function roomOf(t: Task): string {
  return t.place_name ?? t.site_name ?? 'No room said'
}

const SNAG_EMPTY: Record<View, string> = {
  all: 'Nothing to fix', mine: 'No snags given to you', overdue: 'Nothing late', done: 'Nothing fixed yet',
}

const EMPTY: Record<View, { title: string; about: string }> = {
  mine: { title: 'Nothing given to you', about: '' },
  all: { title: 'No open tasks', about: '' },
  overdue: { title: 'Nothing late', about: '' },
  done: { title: 'Nothing done yet', about: '' },
}

function TaskRow({ task: t, today, selected, onPick, chip }: { task: Task; today: string; selected: boolean; onPick: () => void; chip: boolean }) {
  return (
    <button
      type="button"
      onClick={onPick}
      aria-current={selected || undefined}
      className={cn('flex w-full gap-3 border-b px-3 py-3 text-left transition last:border-b-0 hover:bg-muted/40 sm:px-4', selected && 'bg-yellow-50 shadow-[inset_0_0_0_2px_theme(colors.yellow.300)] dark:bg-yellow-950/40')}
    >
      <span className="mt-0.5 w-11 shrink-0 text-xs font-semibold text-muted-foreground tabular-nums">{t.ref}</span>
      <span className="flex min-w-0 flex-1 flex-col gap-1.5">
        <span className="flex items-start justify-between gap-2">
          <span className="line-clamp-2 min-w-0 font-semibold">{t.title}</span>
          <span className={cn('shrink-0 text-sm tabular-nums', t.overdue ? 'font-semibold text-destructive' : 'text-muted-foreground')}>{dueWords(t, today)}</span>
        </span>
        <span className="flex items-center justify-between gap-2 text-sm text-muted-foreground">
          <span className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1">
            <span className="inline-flex items-center gap-1.5"><Avatar id={t.assignee_user_id ?? t.assignee_vendor_id} name={t.assigned_to} />{t.assigned_to ?? 'Nobody yet'}</span>
            <span className="inline-flex items-center gap-1.5"><ProjectDot id={t.project_id} />{t.site_name ?? t.project_name}</span>
            {t.place_name && <span className="inline-flex items-center gap-1"><MapPin className="size-3" />{t.place_name}</span>}
            {t.priority !== 'normal' && <span className="text-xs font-semibold text-destructive">{PRIORITY_LABEL[t.priority]}</span>}
            {chip && t.kind === 'snag' && <SnagChip />}
            {t.source === 'whatsapp' && <WhatsAppMark />}
          </span>
          <StatusChip status={t.status} />
        </span>
        {t.status === 'blocked' && t.blocked_reason && <span className="truncate text-xs text-orange-800 dark:text-orange-200">Blocked: {t.blocked_reason}</span>}
        <LineProgress task={t} compact />
      </span>
    </button>
  )
}
