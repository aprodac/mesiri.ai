import * as React from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FileText, MapPin, Paperclip, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DatePicker } from '@/components/ui/date-picker'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useToast } from '@/components/ui/toast-notification'
import { ProjectDot } from '@/components/requests/parts'
import { StateChip } from '@/components/quality/check-detail'
import { WhereFields, useWhere } from '@/components/quality/where-fields'
import { BILL_ACCEPT, billFile } from '@/lib/bill-upload'
import { appNow } from '@/lib/clock'
import { apiErrorMessage } from '@/lib/logo-upload'
import { CUBE_LOOK, addCube, deleteCube, setCubeResult, type Cube } from '@/lib/quality'
import type { AppScope } from '@/lib/scope-types'
import { dayWords } from '@/lib/tasks'
import { useReadOnly } from '@/lib/trial'
import { cn } from '@/lib/utils'

// QC-01: concrete cube tests. One row per set: what was poured, its grade, and the strength at 7 and 28 days, each
// with the lab's report. The API says where a set stands (backend quality/logic.py cube_state).

const GRADES = [15, 20, 25, 30, 35, 40]

function todayIso(): string {
  const d = appNow()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function CubeRow({ cube: c }: { cube: Cube }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const readOnly = useReadOnly()
  const [age, setAge] = React.useState<7 | 28 | null>(null)
  const [sure, setSure] = React.useState(false)
  const remove = useMutation({
    mutationFn: () => deleteCube(c.id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['quality', 'cubes'] }),
    onError: (err) => toast.error('Not deleted', apiErrorMessage(err)),
  })
  const write = c.may.write && !readOnly
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2.5 px-3 py-3 sm:px-4" data-record-id={c.id}>
      <div className="flex min-w-0 flex-1 basis-56 flex-col gap-1">
        <span className="flex items-center gap-2">
          <span className="truncate font-semibold">{c.title}</span>
          <span className="shrink-0 rounded-md bg-muted px-1.5 py-0.5 text-xs font-semibold tabular-nums">M{c.grade}</span>
        </span>
        <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm text-muted-foreground">
          <span className="inline-flex items-center gap-1.5"><ProjectDot id={c.project_id} />{c.site_name ?? c.project_name}</span>
          {c.place_name && <span className="inline-flex items-center gap-1"><MapPin className="size-3" />{c.place_name}</span>}
          <span>cast {dayWords(c.cast_on)}</span>
        </span>
      </div>
      <Result cube={c} age={7} write={write} onEdit={() => setAge(7)} />
      <Result cube={c} age={28} write={write} onEdit={() => setAge(28)} />
      <span className="flex w-full items-center gap-1 sm:w-40 sm:justify-end">
        <StateChip look={CUBE_LOOK[c.state]} />
        {c.may.delete && !readOnly && (sure
          ? <Button variant="destructive" size="sm" className="h-8" disabled={remove.isPending} onBlur={() => setSure(false)} onClick={() => remove.mutate()}>Delete it</Button>
          : <Button variant="ghost" size="icon" className="size-8 text-muted-foreground" aria-label={`Delete ${c.title}`} onClick={() => setSure(true)}><Trash2 className="size-4" /></Button>)}
      </span>
      {age && <ResultDialog cube={c} age={age} onClose={() => setAge(null)} />}
    </li>
  )
}

function Result({ cube: c, age, write, onEdit }: { cube: Cube; age: 7 | 28; write: boolean; onEdit: () => void }) {
  const value = age === 7 ? c.strength_7 : c.strength_28
  const report = age === 7 ? c.report_7_url : c.report_28_url
  const low = value !== null && (age === 28 ? c.state === 'low' : c.state === 'early_low')
  const due = c.due_age === age && c.due_on
  const old = (Date.parse(todayIso()) - Date.parse(c.cast_on)) / 86_400_000 >= age
  return (
    <div className="flex w-28 flex-col text-sm">
      <span className="text-xs text-muted-foreground">{age} days</span>
      {value !== null ? (
        <span className="flex items-center gap-1.5">
          <button type="button" disabled={!write} onClick={onEdit} className={cn('font-semibold tabular-nums enabled:hover:underline', low && (age === 28 ? 'text-destructive' : 'text-draft'))} aria-label={`${age}-day strength ${value}`}>{value}</button>
          <span className="text-xs text-muted-foreground">N/mm²</span>
          {report && <a href={report} target="_blank" rel="noreferrer" aria-label={`${age}-day lab report`} className="text-muted-foreground hover:text-foreground"><FileText className="size-3.5" /></a>}
        </span>
      ) : write && old ? (
        <button type="button" onClick={onEdit} className="w-fit text-left font-semibold text-blueprint hover:underline">Add result</button>
      ) : (
        <span className="text-muted-foreground tabular-nums">{due ? dayWords(c.due_on!) : '–'}</span>
      )}
    </div>
  )
}

function ResultDialog({ cube: c, age, onClose }: { cube: Cube; age: 7 | 28; onClose: () => void }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const had = age === 7 ? c.strength_7 : c.strength_28
  const [value, setValue] = React.useState(had ?? '')
  const [file, setFile] = React.useState<File | null>(null)
  const input = React.useRef<HTMLInputElement>(null)
  const save = useMutation({
    mutationFn: async (strength: string | null) => setCubeResult(c.id, { age, strength, file: strength && file ? await billFile(file, 'the report') : null }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['quality', 'cubes'] }); onClose() },
    onError: (err) => toast.error('Result not saved', apiErrorMessage(err)),
  })
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader><DialogTitle>{age}-day result</DialogTitle></DialogHeader>
        <form id="cube-result" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (Number(value) > 0) save.mutate(value) }}>
          <p className="text-sm text-muted-foreground">{c.title}, M{c.grade}</p>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="cube-strength">Average strength, N/mm²</Label>
            <Input id="cube-strength" autoFocus type="number" inputMode="decimal" min="0" max="200" step="0.01" value={value} onChange={(e) => setValue(e.target.value)} placeholder="27.4" />
          </div>
          <Button type="button" variant="outline" className="w-fit max-w-full gap-2" onClick={() => input.current?.click()}><Paperclip className="size-4 shrink-0" /><span className="truncate">{file ? file.name : 'Lab report (photo or PDF)'}</span></Button>
          <input ref={input} type="file" accept={BILL_ACCEPT} className="hidden" aria-hidden tabIndex={-1} onChange={(e) => { setFile(e.target.files?.[0] ?? file); e.target.value = '' }} />
        </form>
        <DialogFooter>
          {had !== null && <Button variant="ghost" className="mr-auto text-destructive" disabled={save.isPending} onClick={() => save.mutate(null)}>Remove result</Button>}
          <Button type="submit" form="cube-result" disabled={!(Number(value) > 0) || save.isPending}>{save.isPending ? 'Saving…' : 'Save result'}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export function NewCubeDialog({ open, onOpenChange, scope }: { open: boolean; onOpenChange: (open: boolean) => void; scope: AppScope }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const where = useWhere(open, scope)
  const [title, setTitle] = React.useState('')
  const [grade, setGrade] = React.useState('25')
  const [cast, setCast] = React.useState('')
  React.useEffect(() => { if (open) { setTitle(''); setGrade('25'); setCast(todayIso()) } }, [open])
  const save = useMutation({
    mutationFn: () => addCube({ project_id: where.projectId, title: title.trim(), grade: Number(grade), cast_on: cast, site_id: where.siteId || null, place_id: where.placeId || null }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['quality', 'cubes'] }); toast.success('Cubes added'); onOpenChange(false) },
    onError: (err) => toast.error('Cubes not saved', apiErrorMessage(err)),
  })
  const ready = !!where.projectId && !!title.trim() && Number(grade) >= 5 && !!cast && !save.isPending
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader><DialogTitle>Cubes taken</DialogTitle></DialogHeader>
        <form id="new-cube" className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (ready) save.mutate() }}>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="cube-title">What was poured</Label>
            <Input id="cube-title" autoFocus value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="First floor slab" />
          </div>
          <WhereFields where={where} />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="cube-grade">Grade (M)</Label>
              <Input id="cube-grade" type="number" inputMode="numeric" min="5" max="100" step="1" list="cube-grades" value={grade} onChange={(e) => setGrade(e.target.value)} />
              <datalist id="cube-grades">{GRADES.map((g) => <option key={g} value={g} />)}</datalist>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="cube-cast">Cast on</Label>
              <DatePicker id="cube-cast" value={cast} max={todayIso()} onChange={setCast} />
            </div>
          </div>
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="new-cube" disabled={!ready}>{save.isPending ? 'Saving…' : 'Add cubes'}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
