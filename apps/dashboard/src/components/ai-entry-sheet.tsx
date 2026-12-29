import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Camera, Check, CheckCircle2, Clock, Undo2, XCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { useToast } from '@/components/ui/toast-notification'
import {
  ENTRY_LOOK,
  acceptAiEntry,
  addAiEntryPhoto,
  fetchAiEntry,
  fetchAiEntryPhoto,
  seenAiEntry,
  sendBackAiEntry,
  withdrawAiEntry,
  type AiEntry,
} from '@/lib/ai-entries'
import { BILL_ACCEPT, billFile } from '@/lib/bill-upload'
import { apiErrorMessage } from '@/lib/logo-upload'
import { cn } from '@/lib/utils'

// AIC-06: one entry from an AI app, in a side panel: its state, what is recorded, the person's own words beside it,
// what to look at twice, the photo, and the decision. Opened from Approvals (to decide) and from AI apps (my own).

const ICON = { wait: Clock, ok: CheckCircle2, bad: Undo2, off: XCircle }

export function EntryStatusChip({ entry, className }: { entry: AiEntry; className?: string }) {
  const Icon = ICON[entry.tone]
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold', ENTRY_LOOK[entry.tone], className)}>
      <Icon className="size-3.5" aria-hidden />{entry.status_words}
    </span>
  )
}

function useRefreshEntries() {
  const queryClient = useQueryClient()
  return () => {
    for (const k of ['approvals', 'ai-entries']) void queryClient.invalidateQueries({ queryKey: [k] })
  }
}

/** Accept or send back, for the row and the panel. */
export function useDecideEntry(onDone?: () => void) {
  const toast = useToast()
  const refresh = useRefreshEntries()
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason?: string }) => (reason ? sendBackAiEntry(id, reason) : acceptAiEntry(id)),
    onSuccess: (entry) => {
      if (entry.status === 'sent_back') toast.success('Sent back', `${entry.person} sees why.`)
      else if (entry.note) toast.error('Accepted, without its photo', entry.note)
      else toast.success('Accepted', entry.title)
      onDone?.()
    },
    onError: (err) => toast.error('Not done', apiErrorMessage(err)),
    onSettled: refresh,
  })
}

export function AiEntrySheet({ id, onClose, sendBack = false }: { id: string | null; onClose: () => void; sendBack?: boolean }) {
  const query = useQuery({ queryKey: ['ai-entries', 'one', id], queryFn: () => fetchAiEntry(id!), enabled: !!id })
  return (
    <Sheet open={!!id} onOpenChange={(o) => { if (!o) onClose() }}>
      <SheetContent side="right" className="w-full gap-0 overflow-y-auto p-0 sm:max-w-[460px]">
        <SheetHeader className="border-b p-4 pr-12">
          <SheetTitle>{query.data?.title ?? 'Entry'}</SheetTitle>
          <SheetDescription>
            {query.data ? [query.data.project, query.data.site].filter(Boolean).join(' · ') || 'Company' : 'From an AI app'}
          </SheetDescription>
        </SheetHeader>
        {query.data ? (
          <EntryDetail key={query.data.id} entry={query.data} onClose={onClose} startSendingBack={sendBack} />
        ) : query.isError ? (
          <p className="p-4 text-sm" role="alert">{apiErrorMessage(query.error)}</p>
        ) : (
          <div className="p-4"><Skeleton className="h-48 w-full" /></div>
        )}
      </SheetContent>
    </Sheet>
  )
}

function EntryDetail({ entry, onClose, startSendingBack }: { entry: AiEntry; onClose: () => void; startSendingBack: boolean }) {
  const toast = useToast()
  const refresh = useRefreshEntries()
  const [asking, setAsking] = React.useState(startSendingBack && entry.can_decide)
  const [reason, setReason] = React.useState('')
  const file = React.useRef<HTMLInputElement>(null)
  const decide = useDecideEntry(onClose)
  const mine = useMutation({
    mutationFn: async (what: 'withdraw' | 'seen' | File) => {
      if (what === 'withdraw') return withdrawAiEntry(entry.id)
      if (what === 'seen') return seenAiEntry(entry.id)
      return addAiEntryPhoto(entry.id, await billFile(what, 'this entry'))
    },
    onSuccess: (_, what) => {
      toast.success(what === 'withdraw' ? 'Withdrawn' : what === 'seen' ? 'Marked as seen' : 'Photo added')
      if (what === 'withdraw' || what === 'seen') onClose()
    },
    onError: (err) => toast.error('Not done', err instanceof Error && !('response' in err) ? err.message : apiErrorMessage(err)),
    onSettled: refresh,
  })
  const counts = entry.counted ? 'It counts in the records and reports now.' : 'It is not in the records or reports.'
  const busy = decide.isPending || mine.isPending

  return (
    <div className="flex flex-1 flex-col">
      <div className="flex flex-1 flex-col gap-4 p-4 text-sm">
        <div className="flex flex-col gap-1.5">
          <EntryStatusChip entry={entry} className="w-fit px-2.5 py-1 text-sm" />
          <p className="text-muted-foreground">{counts}</p>
        </div>
        {entry.reason && (
          <div className="rounded-lg bg-rose-50 px-3 py-2 text-rose-900 dark:bg-rose-950/50 dark:text-rose-100">
            <span className="block text-xs font-semibold">Sent back{entry.decided_by && ` by ${entry.decided_by}`}</span>
            {entry.reason}
          </div>
        )}
        {entry.error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-rose-900 dark:bg-rose-950/50 dark:text-rose-100">{entry.error}</p>}
        {entry.flags.length > 0 && (
          <ul className="flex flex-col gap-1.5 rounded-lg bg-orange-50 px-3 py-2 font-medium text-orange-900 dark:bg-orange-950/50 dark:text-orange-100">
            {entry.flags.map((f) => <li key={f} className="flex gap-2"><AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />{f}</li>)}
          </ul>
        )}
        {entry.said && (
          <div className="rounded-lg bg-muted px-3 py-2">
            <span className="block text-xs font-semibold text-muted-foreground">In {entry.mine ? 'your' : `${entry.person}'s`} words</span>
            <span className="break-words">{entry.said}</span>
          </div>
        )}
        <dl className="divide-y rounded-lg border">
          {entry.lines.map((l, i) => (
            <div key={i} className="flex justify-between gap-4 px-3 py-2">
              <dt className="text-muted-foreground">{l.label}</dt>
              <dd className="min-w-0 text-right font-semibold break-words tabular-nums">{l.value}</dd>
            </div>
          ))}
        </dl>
        {entry.has_photo && <EntryPhoto id={entry.id} />}
        <p className="text-xs text-muted-foreground">
          {entry.person}, from {entry.app || 'an AI app'} · {new Date(entry.sent_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}
          {entry.status === 'accepted' && entry.decided_by && ` · accepted by ${entry.decided_by}`}
        </p>
      </div>

      {(entry.can_decide || entry.can_withdraw || entry.can_add_photo || (entry.mine && entry.status === 'sent_back')) && (
        <div className="sticky bottom-0 flex flex-col gap-3 border-t bg-background p-4">
          {entry.can_decide && asking ? (
            <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (reason.trim()) decide.mutate({ id: entry.id, reason: reason.trim() }) }}>
              <label className="flex flex-col gap-1.5 text-sm font-semibold">
                What is wrong?
                <textarea
                  autoFocus
                  rows={3}
                  maxLength={500}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="It was 40 bags, not 50."
                  className="w-full rounded-md border bg-background px-3 py-2 text-base font-normal outline-none focus-visible:ring-2 focus-visible:ring-ring sm:text-sm"
                />
              </label>
              {entry.counted && <p className="text-xs text-muted-foreground">Already saved: it stays until {entry.person} corrects it.</p>}
              <div className="flex gap-2">
                <Button type="submit" variant="destructive" className="h-11 flex-1" disabled={!reason.trim() || busy}>Send back</Button>
                <Button type="button" variant="outline" className="h-11" onClick={() => setAsking(false)}>Cancel</Button>
              </div>
            </form>
          ) : entry.can_decide ? (
            <div className="flex gap-2">
              <Button className="h-11 flex-1" disabled={busy} onClick={() => decide.mutate({ id: entry.id })}><Check className="size-4" />Accept</Button>
              <Button variant="outline" className="h-11 flex-1" disabled={busy} onClick={() => setAsking(true)}><Undo2 className="size-4" />Send back</Button>
            </div>
          ) : null}
          {entry.mine && (
            <div className="flex gap-2">
              {entry.can_add_photo && (
                <>
                  <input ref={file} type="file" accept={BILL_ACCEPT} className="hidden" aria-label="Photo for this entry"
                    onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) mine.mutate(f) }} />
                  <Button variant="outline" className="h-11 flex-1" disabled={busy} onClick={() => file.current?.click()}>
                    <Camera className="size-4" />{entry.has_photo ? 'Change photo' : 'Add photo'}
                  </Button>
                </>
              )}
              {entry.can_withdraw && <Button variant="outline" className="h-11 flex-1 text-destructive" disabled={busy} onClick={() => mine.mutate('withdraw')}>Withdraw</Button>}
              {entry.status === 'sent_back' && <Button className="h-11 flex-1" disabled={busy} onClick={() => mine.mutate('seen')}><Check className="size-4" />Got it</Button>}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

/** The photo needs the login, so it is read as a file and shown from memory. */
function EntryPhoto({ id }: { id: string }) {
  const query = useQuery({ queryKey: ['ai-entries', 'photo', id], queryFn: () => fetchAiEntryPhoto(id) })
  const [url, setUrl] = React.useState<string | null>(null)
  React.useEffect(() => {
    if (!query.data) return
    const made = URL.createObjectURL(query.data)
    setUrl(made)
    return () => URL.revokeObjectURL(made)
  }, [query.data])
  if (query.isError) return <p className="text-muted-foreground">The photo did not load.</p>
  if (!url || !query.data) return <Skeleton className="h-40 w-full" />
  return (
    <a href={url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-lg border">
      {query.data.type === 'application/pdf'
        ? <span className="block px-3 py-3 font-semibold underline">Open the PDF</span>
        : <img src={url} alt="Sent with this entry" className="max-h-80 w-full bg-muted object-contain" />}
    </a>
  )
}
