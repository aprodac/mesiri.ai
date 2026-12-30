import * as React from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowRight, CalendarDays, CalendarRange, Check, CheckCircle2, ChevronRight, FileSpreadsheet, FolderOpen, Handshake, HardHat, MapPin,
  Lock, Rocket, ScrollText, Store, type LucideIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { useToast } from '@/components/ui/toast-notification'
import { PageError } from '@/components/dpr-page'
import { BoqImportDialog } from '@/components/schedule/boq-import-dialog'
import { Hint } from '@/components/hint'
import { ContractDialog } from '@/components/billing/contract-dialog'
import { NewProjectButton } from '@/components/new-project-button'
import { useAuth } from '@/lib/AuthContext'
import { mayBill } from '@/lib/billing'
import { ProjectPickList, StageChip, usePlanningProject } from '@/components/schedule/project-picker'
import { apiErrorMessage } from '@/lib/logo-upload'
import { usePageTitle } from '@/lib/page-title'
import { fetchProjectStart, fetchSchedule, plural, shortDay, updateProjectStart, type ProjectStart, type Stage, type StartStep } from '@/lib/schedule'
import { useReadOnly } from '@/lib/trial'
import { cn } from '@/lib/utils'
import { ModuleHeader } from '@/components/page/module-header'
import { DatePicker } from '@/components/ui/date-picker'

// ST-05: Planning › Project start. The day a job is won, one page takes it to "work starts": the stage and the
// contract dates, the BOQ from the estimate Excel, the schedule, sites, the site team on WhatsApp, suppliers and
// opening stock, work orders. Each step says what is done and opens the place to do the rest; the next one is
// highlighted. Everything set here is used later by the DPR, purchasing, subcontracts and cost control.

const ICONS: Record<StartStep['key'], LucideIcon> = {
  dates: CalendarDays, contract: ScrollText, documents: FolderOpen, boq: FileSpreadsheet, schedule: CalendarRange, sites: MapPin, team: HardHat, suppliers: Store, work_orders: Handshake,
}

// UX-27: why each step matters, in its "?" beside the title (read or listened to), not a grey line under every step.
const WHY: Record<StartStep['key'], { text: string; example?: string }> = {
  dates: { text: 'When work starts, and the handover date the contract promises the client. Mesiri measures every delay against the handover date.', example: 'Start 2 Nov 2026, handover 31 Jul 2027: about 9 months.' },
  contract: { text: 'Who the client is and the money terms of the agreement: the contract value, retention held back, the advance and how it is paid back, GST and TDS. Every bill to the client is worked out from these.' },
  documents: { text: 'The signed agreement and the drawings the site builds from. When a drawing changes, upload the new one: the site is told, and the old one is marked out of date.' },
  boq: { text: 'The BOQ is the list of every item of work with its quantity and the rate the client pays. Upload the estimate Excel you already have: it becomes the BOQ and your budget.', example: '4.1 Plastering, 1,200 sqm at ₹420 a sqm.' },
  schedule: { text: 'When each part of the work happens, and what has to finish first. It fills itself as the site reports work, so a delay shows the same day.' },
  sites: { text: 'The places where work happens in this project (a block, a tower). Each gets its own daily report.' },
  team: { text: 'Who reports from each site: the site engineer and the project manager. What they report becomes the data.' },
  suppliers: { text: 'The shops you buy from. Orders, deliveries and their bills then match up from the first day.' },
  work_orders: { text: 'Agreements with subcontractors: what work, at what rate. Their bills are then checked against the work measured.' },
}

/** WEB-100: a project made here opens on its own start steps. */
const startSteps = (id: string) => `/planning/setup?project=${id}`

export default function ProjectStartPage() {
  usePageTitle('Project start')
  const projectId = usePlanningProject()
  if (!projectId) {
    return (
      <div className="mx-auto flex w-full flex-col gap-4 pb-8 sm:px-2">
        <Heading><NewProjectButton afterCreate={startSteps} guide="setup.new" /></Heading>
        <p className="text-sm text-muted-foreground">Pick the project you are starting, or start a new one.</p>
        <ProjectPickList to={startSteps} empty="No projects yet. Won a job? New project starts it here." newProject={false} />
      </div>
    )
  }
  return <StartView key={projectId} projectId={projectId} />
}

function Heading({ children, chip }: { children?: React.ReactNode; chip?: React.ReactNode }) {
  return (
    <ModuleHeader icon={Rocket} title="Project start" chip={chip}>{children}</ModuleHeader>
  )
}

function StartView({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const readOnly = useReadOnly()
  const start = useQuery({ queryKey: ['project-start', projectId], queryFn: () => fetchProjectStart(projectId) })
  const schedule = useQuery({ queryKey: ['schedule', projectId], queryFn: () => fetchSchedule(projectId) })
  const [importing, setImporting] = React.useState(false)
  const update = useMutation({
    mutationFn: (body: { stage?: Stage; start_date?: string; planned_finish?: string }) => updateProjectStart(projectId, body),
    onSuccess: (r) => {
      queryClient.setQueryData(['project-start', projectId], r)
      for (const k of ['lifecycle', 'schedule']) queryClient.invalidateQueries({ queryKey: [k] })
      toast.success('Saved')
    },
    onError: (e) => toast.error('Not saved', apiErrorMessage(e)),
  })

  if (start.isLoading) return <div className="mx-auto flex w-full animate-pulse flex-col gap-4 sm:px-2"><div className="h-10 w-64 rounded bg-muted" /><div className="h-24 rounded-xl bg-muted/60" /><div className="h-96 rounded-xl bg-muted/60" /></div>
  if (start.isError || !start.data) return <PageError message="The project did not load." onRetry={() => start.refetch()} back={{ to: '/planning/setup', label: 'All projects' }} />

  const d = start.data
  const canEdit = d.can_edit && !readOnly
  const pct = Math.round((d.done / d.total) * 100)
  const sched = schedule.data

  return (
    <div className="mx-auto flex w-full flex-col gap-5 pb-12 sm:px-2">
      <Heading chip={<StageChip stage={d.project.stage} label={d.project.stage_label} />}>
        <NewProjectButton afterCreate={startSteps} guide="setup.new" variant="outline" className="gap-1.5 bg-card" />
      </Heading>

      <StageTrack data={d} canEdit={canEdit} onPick={(stage) => update.mutate({ stage })} />

      <div className={cn('grid items-start gap-5', sched && sched.summary.scheduled > 0 && 'lg:grid-cols-[minmax(0,1fr)_300px]')}>
        <section className="flex flex-col gap-3">
          <div className="flex items-center gap-3">
            <span className="flex h-2 flex-1 gap-1" role="img" aria-label={`${d.done} of ${d.total} done (${pct}%)`}>
              {d.steps.map((st) => (
                <span key={st.key} title={st.title} className={cn('h-full flex-1 rounded-full', st.done ? 'bg-success' : d.next === st.key ? 'bg-primary' : 'bg-muted')} />
              ))}
            </span>
            <span className="text-sm font-semibold tabular-nums">{d.done}<span className="font-normal text-muted-foreground">/{d.total}</span></span>
          </div>
          {d.ready && (
            <div className="flex items-center gap-2 rounded-xl border border-success/25 bg-success-soft px-4 py-3 text-sm text-success">
              <CheckCircle2 className="size-5 shrink-0" />
              <strong>Ready for site</strong>
            </div>
          )}
          <ol className="flex flex-col gap-2" data-guide="setup.steps">
            {d.steps.map((step, i) => (
              <StepCard key={step.key} n={i + 1} step={step} next={d.next === step.key} projectId={projectId} data={d} canEdit={canEdit}
                saving={update.isPending} onDates={(body) => update.mutate(body)} onImport={() => setImporting(true)} />
            ))}
          </ol>
        </section>

        {sched && sched.summary.scheduled > 0 && (
        <aside className="flex flex-col gap-4 lg:sticky lg:top-4">
          {(
            <Link to={`/planning/schedule?project=${projectId}`} className="flex flex-col gap-2 rounded-xl border p-4 hover:bg-muted/40" data-guide="setup.schedule">
              <span className="flex items-center justify-between text-sm font-semibold"><span className="flex items-center gap-2"><CalendarRange className="size-4" /> Schedule today</span><ChevronRight className="size-4 text-muted-foreground" /></span>
              <span className="grid grid-cols-3 gap-2 text-center">
                <Mini label="Done" value={sched.summary.progress !== null ? `${sched.summary.progress}%` : '—'} />
                <Mini label="Late" value={String(sched.summary.counts.late ?? 0)} bad={!!sched.summary.counts.late} />
                <Mini label="Finish" value={shortDay(sched.summary.forecast_finish, sched.today)} bad={sched.summary.slip_days > 0} />
              </span>
            </Link>
          )}
        </aside>
        )}
      </div>

      <BoqImportDialog projectId={projectId} projectName={d.project.name} open={importing} onOpenChange={setImporting} />
    </div>
  )
}

function StageTrack({ data, canEdit, onPick }: { data: ProjectStart; canEdit: boolean; onPick: (s: Stage) => void }) {
  const at = data.stages.findIndex((s) => s.key === data.project.stage)
  return (
    <nav aria-label="Project stage" className="overflow-x-auto rounded-xl border bg-card p-1.5" data-guide="setup.stage">
      <ol className="flex min-w-max items-center gap-1">
        {data.stages.map((s, i) => {
          const done = i < at
          const now = i === at
          return (
            <li key={s.key} className="flex items-center gap-1">
              <button type="button" disabled={!canEdit || now} onClick={() => onPick(s.key)} aria-current={now ? 'step' : undefined}
                title={canEdit && !now ? `Move the project to ${s.label}` : undefined}
                className={cn('flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition',
                  now ? 'bg-foreground font-semibold text-background' : done ? 'text-foreground hover:bg-muted' : 'text-muted-foreground hover:bg-muted',
                  !canEdit && 'cursor-default')}>
                <span className={cn('flex size-5 items-center justify-center rounded-full text-[11px] font-bold', now ? 'bg-background text-foreground' : done ? 'bg-success text-white' : 'bg-muted')}>
                  {done ? <Check className="size-3" /> : i + 1}
                </span>
                {s.label}
              </button>
              {i < data.stages.length - 1 && <ChevronRight className="size-4 text-muted-foreground/50" />}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

function StepCard({
  n, step, next, projectId, data, canEdit, saving, onDates, onImport,
}: {
  n: number
  step: StartStep
  next: boolean
  projectId: string
  data: ProjectStart
  canEdit: boolean
  saving: boolean
  onDates: (b: { start_date?: string; planned_finish?: string }) => void
  onImport: () => void
}) {
  const Icon = ICONS[step.key]
  const { me } = useAuth()
  const [contractOpen, setContractOpen] = React.useState(false)
  const [startDate, setStartDate] = React.useState(data.project.start_date ?? '')
  const [finish, setFinish] = React.useState(data.project.planned_finish ?? '')
  React.useEffect(() => { setStartDate(data.project.start_date ?? ''); setFinish(data.project.planned_finish ?? '') }, [data.project.start_date, data.project.planned_finish])
  const months = startDate && finish ? Math.round((new Date(finish).getTime() - new Date(startDate).getTime()) / (30.44 * 86_400_000)) : null

  const actions: Record<StartStep['key'], React.ReactNode> = {
    dates: null,
    contract: mayBill(me?.role) ? (
      <>
        <Button size="sm" variant={step.done ? 'outline' : 'default'} onClick={() => setContractOpen(true)} className="gap-1.5" data-guide="setup.contract"><ScrollText className="size-4" /> {step.done ? 'Contract terms' : 'Set the client and contract'}</Button>
        {step.done && <Button size="sm" variant="ghost" asChild><Link to={`/billing/ra-bills?project=${projectId}`}>RA bills <ArrowRight className="size-3.5" /></Link></Button>}
        <ContractDialog projectId={projectId} open={contractOpen} onOpenChange={setContractOpen} />
      </>
    ) : <span className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs text-muted-foreground" title="Set by the owner, an admin or finance"><Lock className="size-3" aria-hidden /> Owner · admin · finance</span>,
    documents: <Button size="sm" variant="outline" asChild><Link to={`/planning/documents?project=${projectId}`}>{step.done ? 'Documents' : 'Add them'} <ArrowRight className="size-3.5" /></Link></Button>,
    boq: (
      <>
        {canEdit && <Button size="sm" variant={step.done ? 'outline' : 'default'} onClick={onImport} className="gap-1.5" data-guide="setup.boq"><FileSpreadsheet className="size-4" /> {step.done ? 'Import more' : 'Upload the BOQ Excel'}</Button>}
        {step.done && <Button size="sm" variant="ghost" asChild><Link to={`/projects/${projectId}/boq`}>Open the BOQ <ArrowRight className="size-3.5" /></Link></Button>}
      </>
    ),
    schedule: <Button size="sm" variant={next ? 'default' : 'outline'} asChild><Link to={`/planning/schedule?project=${projectId}`} className="gap-1.5"><CalendarRange className="size-4" /> {step.done ? 'Open the schedule' : 'Plan the schedule'}</Link></Button>,
    sites: <Button size="sm" variant="outline" asChild><Link to={`/projects/${projectId}`}>{step.done ? 'Sites' : 'Add a site'} <ArrowRight className="size-3.5" /></Link></Button>,
    team: <Button size="sm" variant={next ? 'default' : 'outline'} asChild><Link to={`/projects/${projectId}`}>{step.done ? 'The team' : 'Add the site engineer'} <ArrowRight className="size-3.5" /></Link></Button>,
    suppliers: (
      <>
        <Button size="sm" variant="outline" asChild><Link to="/finance/vendors">Suppliers</Link></Button>
        <Button size="sm" variant="ghost" asChild><Link to="/materials?view=items">Items & opening stock <ArrowRight className="size-3.5" /></Link></Button>
      </>
    ),
    work_orders: <Button size="sm" variant="outline" asChild><Link to="/subcontract/work-orders">Work orders <ArrowRight className="size-3.5" /></Link></Button>,
  }

  const compact = step.done && !next
  // The step's meaning is in its "?" (WHY); the line under the title shows only figures ("0 of 2 activities have dates").
  const figure = /\d/.test(step.detail) ? step.detail : null
  if (compact) {
    return (
      <li className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border bg-card px-4 py-2.5">
        <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-success-soft text-success"><Check className="size-4" strokeWidth={3} aria-label="Done" /></span>
        <span className="text-xs text-muted-foreground tabular-nums">{n}</span>
        <h3 className="flex items-center gap-1 font-medium">{step.title}<Hint title={step.title} text={WHY[step.key].text} example={WHY[step.key].example} /></h3>
        {figure && <span className="text-xs text-muted-foreground">{figure}</span>}
        <div className="ml-auto flex flex-wrap items-center gap-1.5">{step.key === 'dates' ? <span className="text-sm tabular-nums">{shortDay(data.project.start_date)} → {shortDay(data.project.planned_finish)}</span> : actions[step.key]}</div>
      </li>
    )
  }

  return (
    <li data-guide={next ? 'setup.next' : undefined} className={cn('flex gap-3 rounded-xl border bg-card p-4 transition', next && 'border-primary/60 bg-primary/5 shadow-sm ring-1 ring-primary/30')}>
      <span className={cn('flex size-9 shrink-0 items-center justify-center rounded-lg', next ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground')}>
        <Icon className="size-4" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-x-2">
          <span className="text-xs text-muted-foreground tabular-nums">{n}</span>
          <h3 className="flex items-center gap-1 font-semibold">{step.title}<Hint title={step.title} text={WHY[step.key].text} example={WHY[step.key].example} /></h3>
          {step.optional && <span className="rounded-full bg-muted px-1.5 py-px text-[10.5px] text-muted-foreground">optional</span>}
          {next && <span className="rounded-full bg-primary px-2 py-0.5 text-[11px] font-bold text-primary-foreground">Next</span>}
        </div>
        {figure && <p className="text-sm text-muted-foreground">{figure}</p>}
        {step.key === 'dates' ? (
          canEdit ? (
            <form className="flex flex-wrap items-end gap-2" data-guide="setup.dates" onSubmit={(e) => { e.preventDefault(); onDates({ start_date: startDate || undefined, planned_finish: finish || undefined }) }}>
              <div className="flex flex-col gap-1"><Label htmlFor="ps-start" className="text-xs">Work starts</Label><DatePicker id="ps-start" value={startDate} onChange={(v) => setStartDate(v)} className="w-40" /></div>
              <div className="flex flex-col gap-1"><Label htmlFor="ps-finish" className="text-xs">Handover (contract)</Label><DatePicker id="ps-finish" value={finish} min={startDate || undefined} onChange={(v) => setFinish(v)} className="w-40" /></div>
              <Button size="sm" type="submit" disabled={saving || (!startDate && !finish) || (startDate === (data.project.start_date ?? '') && finish === (data.project.planned_finish ?? ''))}>Save dates</Button>
              {months !== null && months >= 0 && <span className="pb-2 text-xs text-muted-foreground">{plural(months, 'month')}</span>}
            </form>
          ) : (
            <p className="text-sm">{shortDay(data.project.start_date)} → {shortDay(data.project.planned_finish)}</p>
          )
        ) : (
          <div className="flex flex-wrap items-center gap-2">{actions[step.key]}</div>
        )}
      </div>
    </li>
  )
}


function Mini({ label, value, bad }: { label: string; value: string; bad?: boolean }) {
  return (
    <span className="flex flex-col rounded-lg bg-muted/50 px-2 py-1.5">
      <span className={cn('text-base font-semibold tabular-nums', bad && 'text-red-700 dark:text-red-300')}>{value}</span>
      <span className="text-[11px] text-muted-foreground">{label}</span>
    </span>
  )
}
