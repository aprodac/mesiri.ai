import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Camera, Check as Tick, FileText, ListPlus, MapPin, Plus, ShieldCheck, Trash2, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useToast } from '@/components/ui/toast-notification'
import { ProjectDot } from '@/components/requests/parts'
import { NewTaskDialog } from '@/components/tasks/new-task-dialog'
import { BILL_ACCEPT, billFile } from '@/lib/bill-upload'
import { apiErrorMessage } from '@/lib/logo-upload'
import { addPoint, answerPoint, checkLook, deleteCheck, fetchCheck, passCheck, type Answer, type Check, type CheckDetail as Detail, type CheckPoint } from '@/lib/quality'
import { ago } from '@/lib/requests'
import { useScope } from '@/lib/ScopeContext'
import type { TaskPrefill } from '@/lib/tasks'
import { useReadOnly } from '@/lib/trial'
import { cn } from '@/lib/utils'

// QC-01: one check, point by point. Every answer is saved as it is tapped, so a check started on a phone at the slab
// is never lost. A point that is not OK takes a note and a photo, and can become a snag. Passing locks it.

export function StateChip({ look }: { look: { label: string; chip: string } }) {
  return <span className={cn('inline-flex shrink-0 items-center rounded-md px-1.5 py-0.5 text-xs font-semibold whitespace-nowrap tabular-nums', look.chip)}>{look.label}</span>
}

export function CheckDetail({ check: row, onGone, inSheet = false }: { check: Check; onGone: () => void; inSheet?: boolean }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const readOnly = useReadOnly()
  const { scope } = useScope()
  const key = ['quality', 'check', row.id]
  const { data: check } = useQuery({ queryKey: key, queryFn: () => fetchCheck(row.id) })
  const [extra, setExtra] = React.useState('')
  const [snag, setSnag] = React.useState<TaskPrefill | null>(null)
  const [sure, setSure] = React.useState(false)
  React.useEffect(() => { setExtra(''); setSnag(null); setSure(false) }, [row.id])

  const saved = (c: Detail) => {
    queryClient.setQueryData(key, c)
    queryClient.invalidateQueries({ queryKey: ['quality', 'checks'] })
  }
  const fail = (err: unknown) => { toast.error('Not saved', apiErrorMessage(err)); queryClient.invalidateQueries({ queryKey: key }) }
  const answer = useMutation({
    mutationFn: async ({ n, file, ...body }: { n: number; answer: Answer | null; note?: string | null; file?: File }) =>
      answerPoint(row.id, n, { ...body, file: file ? await billFile(file, 'the point') : null }),
    // One at a time, in the order tapped: an older reply never overwrites a newer answer.
    scope: { id: `check-${row.id}` },
    onSuccess: saved,
    onError: fail,
  })
  const add = useMutation({ mutationFn: () => addPoint(row.id, extra.trim()), onSuccess: (c) => { setExtra(''); saved(c) }, onError: fail })
  const pass = useMutation({ mutationFn: () => passCheck(row.id), onSuccess: (c) => { saved(c); toast.success(`${c.ref} passed`) }, onError: fail })
  const remove = useMutation({
    mutationFn: () => deleteCheck(row.id),
    onSuccess: () => { onGone(); queryClient.removeQueries({ queryKey: key }); queryClient.invalidateQueries({ queryKey: ['quality', 'checks'] }) },
    onError: fail,
  })

  const c = check ?? row
  const write = c.may.write && !readOnly
  const makeSnag = (p: CheckPoint) => setSnag({
    project_id: c.project_id, site_id: c.site_id, place_id: c.place_id, quality_check_id: c.id,
    title: p.note || p.text, from: `${c.ref} ${c.title}: ${p.text}`,
  })
  return (
    <div className={cn('flex flex-col gap-4 p-4', inSheet && 'pb-8')}>
      <header className="flex flex-col gap-1.5">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span className="font-semibold text-foreground tabular-nums">{c.ref}</span>
          <ProjectDot id={c.project_id} />
          <span className="truncate">{c.project_name}{c.site_name ? ` › ${c.site_name}` : ''}</span>
        </div>
        <h2 className="text-lg leading-snug font-semibold">{c.title}</h2>
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <StateChip look={checkLook(c)} />
          {c.place_name && <span className="inline-flex items-center gap-1"><MapPin className="size-3.5" />{c.place_name}</span>}
          <span>{c.passed_at ? `by ${c.passed_by_name ?? 'someone'}, ${ago(c.passed_at)}` : `started by ${c.created_by_name ?? 'someone'}, ${ago(c.created_at)}`}</span>
          {c.snags_open > 0 && <span className="font-semibold text-draft">{c.snags_open} snag{c.snags_open > 1 ? 's' : ''} open</span>}
        </div>
      </header>

      {!check && <div className="h-40 animate-pulse rounded-lg bg-muted/50" />}
      <ol className="flex flex-col divide-y rounded-xl border">
        {check?.items.map((p) => (
          <Point key={p.n} point={p} write={write} busy={answer.isPending && answer.variables?.n === p.n}
            onAnswer={(body) => answer.mutate({ n: p.n, ...body })} onSnag={() => makeSnag(p)} />
        ))}
      </ol>

      {check && write && (
        <>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (extra.trim()) add.mutate() }}>
            <Input value={extra} maxLength={200} onChange={(e) => setExtra(e.target.value)} placeholder="Add a point" aria-label="Add a point" />
            <Button type="submit" size="icon" variant="outline" disabled={!extra.trim() || add.isPending} aria-label="Add this point"><Plus className="size-4" /></Button>
          </form>
          <div className="flex flex-wrap items-center gap-2">
            <Button className="gap-1.5" disabled={!!check.why_not_pass || pass.isPending || answer.isPending} onClick={() => pass.mutate()}><ShieldCheck className="size-4" /> Pass the check</Button>
            {check.why_not_pass && <span className="text-sm text-muted-foreground">{check.why_not_pass}</span>}
            {c.may.delete && (sure
              ? <Button variant="destructive" size="sm" className="ml-auto" disabled={remove.isPending} onClick={() => remove.mutate()}>Delete it</Button>
              : <Button variant="ghost" size="icon" className="ml-auto text-muted-foreground" aria-label="Delete this check" onClick={() => setSure(true)}><Trash2 className="size-4" /></Button>)}
          </div>
        </>
      )}
      <NewTaskDialog open={!!snag} onOpenChange={(o) => !o && setSnag(null)} scope={scope} prefill={snag} kind="snag" />
    </div>
  )
}

const CHOICES: { value: Answer; label: string; on: string }[] = [
  { value: 'ok', label: 'OK', on: 'border-success bg-success text-background' },
  { value: 'not_ok', label: 'Not OK', on: 'border-destructive bg-destructive text-white' },
  { value: 'na', label: 'N/A', on: 'border-foreground bg-foreground text-background' },
]

function Point({ point: p, write, busy, onAnswer, onSnag }: {
  point: CheckPoint
  write: boolean
  busy: boolean
  onAnswer: (body: { answer: Answer | null; note?: string | null; file?: File }) => void
  onSnag: () => void
}) {
  const [note, setNote] = React.useState(p.note ?? '')
  React.useEffect(() => setNote(p.note ?? ''), [p.note])
  const photo = React.useRef<HTMLInputElement>(null)
  const saveNote = () => { if (note.trim() !== (p.note ?? '')) onAnswer({ answer: p.answer, note: note.trim() || null }) }
  return (
    <li className="flex flex-col gap-2 px-3 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="min-w-0 flex-1 basis-44 text-sm font-medium">{p.text}</span>
        {write ? (
          <span className="flex shrink-0 gap-1.5" role="group" aria-label={p.text}>
            {CHOICES.map((a) => (
              <button key={a.value} type="button" aria-pressed={p.answer === a.value} disabled={busy}
                onClick={() => onAnswer({ answer: p.answer === a.value ? null : a.value })}
                className={cn('h-10 min-w-12 rounded-lg border px-2.5 text-sm font-semibold sm:h-8', p.answer === a.value ? a.on : 'bg-card hover:bg-muted')}>
                {a.label}
              </button>
            ))}
          </span>
        ) : (
          <span className={cn('inline-flex shrink-0 items-center gap-1 text-sm font-semibold', p.answer === 'ok' ? 'text-success' : p.answer === 'not_ok' ? 'text-destructive' : 'text-muted-foreground')}>
            {p.answer === 'ok' && <Tick className="size-4" />}{p.answer === 'not_ok' && <X className="size-4" />}
            {CHOICES.find((a) => a.value === p.answer)?.label ?? 'Not checked'}
          </span>
        )}
      </div>
      {write && p.answer === 'not_ok' && (
        <div className="flex flex-wrap gap-2">
          <Input className="h-9 min-w-40 flex-1" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} onBlur={saveNote}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); saveNote() } }} placeholder="What is wrong" aria-label="What is wrong" />
          <Button size="sm" variant="outline" className="h-9 gap-1.5" onClick={onSnag}><ListPlus className="size-4" /> Make a snag</Button>
        </div>
      )}
      {!write && p.note && <p className="text-sm text-muted-foreground">{p.note}</p>}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-muted-foreground empty:hidden">
        {p.photo_url && (p.photo_is_pdf
          ? <a href={p.photo_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline"><FileText className="size-3.5" /> PDF</a>
          : <a href={p.photo_url} target="_blank" rel="noreferrer"><img src={p.photo_url} alt={`Photo: ${p.text}`} className="h-16 w-24 rounded-md border object-cover" loading="lazy" /></a>)}
        {write && p.answer && (
          <button type="button" disabled={busy} className="inline-flex min-h-8 items-center gap-1 font-medium text-foreground hover:underline" onClick={() => photo.current?.click()}><Camera className="size-3.5" /> {p.photo_url ? 'Change photo' : 'Photo'}</button>
        )}
        {p.answer && p.by && <span>{p.by}{p.at ? `, ${ago(p.at)}` : ''}</span>}
        {p.was_not_ok && p.answer !== 'not_ok' && <span className="font-medium text-draft">Was not OK{p.note && write ? `: ${p.note}` : ''}</span>}
      </div>
      <input ref={photo} type="file" accept={BILL_ACCEPT} className="hidden" aria-hidden tabIndex={-1}
        onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onAnswer({ answer: p.answer, file: f }) }} />
    </li>
  )
}
