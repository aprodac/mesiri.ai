import * as React from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { PencilLine } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useToast } from '@/components/ui/toast-notification'
import { WhereFields, useWhere } from '@/components/quality/where-fields'
import { apiErrorMessage } from '@/lib/logo-upload'
import { startCheck, type CheckDetail } from '@/lib/quality'
import type { AppScope } from '@/lib/scope-types'
import { cn } from '@/lib/utils'

// QC-01: start a check: pick a ready checklist (or write one's own points), say where, start.

const OWN = 'own'

export function NewCheckDialog({ open, onOpenChange, scope, onStarted }: { open: boolean; onOpenChange: (open: boolean) => void; scope: AppScope; onStarted: (c: CheckDetail) => void }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const where = useWhere(open, scope)
  const [list, setList] = React.useState('')
  const [title, setTitle] = React.useState('')
  const [points, setPoints] = React.useState('')
  React.useEffect(() => { if (open) { setList(''); setTitle(''); setPoints('') } }, [open])
  const own = points.split('\n').map((p) => p.trim()).filter(Boolean)
  const start = useMutation({
    mutationFn: () => startCheck({
      project_id: where.projectId, checklist: list, title: title.trim() || null, site_id: where.siteId || null,
      place_id: where.placeId || null, points: list === OWN ? own : [],
    }),
    onSuccess: (c) => { queryClient.invalidateQueries({ queryKey: ['quality'] }); onOpenChange(false); onStarted(c) },
    onError: (err) => toast.error('Check not started', apiErrorMessage(err)),
  })
  const ready = !!where.projectId && !!list && (list !== OWN || (!!title.trim() && own.length > 0)) && !start.isPending
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader><DialogTitle>New check</DialogTitle></DialogHeader>
        <form id="new-check" className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (ready) start.mutate() }}>
          <WhereFields where={where} />
          {where.options && (
            <fieldset className="flex flex-col gap-1.5">
              <legend className="mb-1.5 text-sm font-medium">What is being checked</legend>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {[...where.options.checklists.map((c) => ({ key: c.key, title: c.title, note: `${c.points.length} points` })), { key: OWN, title: 'My own points', note: '' }].map((c) => (
                  <button key={c.key} type="button" aria-pressed={list === c.key} onClick={() => setList(c.key)}
                    className={cn('flex min-h-11 items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left text-sm font-medium hover:bg-muted/40', list === c.key && 'border-blueprint bg-blueprint-pale')}>
                    {c.title}
                    {c.note ? <span className="shrink-0 text-xs font-normal text-muted-foreground">{c.note}</span> : <PencilLine className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
                  </button>
                ))}
              </div>
            </fieldset>
          )}
          {list && (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="check-title">{list === OWN ? 'Name' : 'Name (optional)'}</Label>
              <Input id="check-title" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder={list === OWN ? 'Lift pit' : 'First floor slab, grid A to C'} />
            </div>
          )}
          {list === OWN && (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="check-points">Points, one per line</Label>
              <textarea id="check-points" rows={5} value={points} onChange={(e) => setPoints(e.target.value)} placeholder={'Pit dry\nWaterproofing done'}
                className="rounded-md border bg-transparent px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring" />
            </div>
          )}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="new-check" disabled={!ready}>{start.isPending ? 'Starting…' : 'Start check'}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
