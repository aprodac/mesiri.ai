import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Camera, Trash2, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useToast } from '@/components/ui/toast-notification'
import { fetchActivitiesApi } from '@/lib/api'
import { apiErrorMessage } from '@/lib/logo-upload'
import { longDate, plural } from '@/lib/site-day'
import { useSiteNames } from '@/lib/site-names'
import { useReadOnly } from '@/lib/trial'
import { addWorkPhotos, removeWorkPhoto, MAX_PHOTOS, PHOTO_ACCEPT } from '@/lib/work-photos'
import { cn } from '@/lib/utils'

// WEB-106: site photos from the dashboard, in one place: the button on a piece of work (Site log, the site's day, Places),
// the button that takes a wrong one off, the picker inside a form (Record a site's day), and the dialog that asks which work (Photos).

/** Sends photos to a piece of work, says how it went, and refreshes what shows them. */
function useAddPhotos() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [sending, setSending] = React.useState<string | null>(null)
  const send = async (activityId: string, files: File[]): Promise<File[]> => {
    setSending(`0 of ${files.length}`)
    const { added, failed, error } = await addWorkPhotos(activityId, files, (n) => setSending(`${n} of ${files.length}`))
    setSending(null)
    if (added) void queryClient.invalidateQueries()
    if (failed.length) toast.error(`${plural(failed.length, 'photo')} not added`, apiErrorMessage(error))
    else toast.success(added ? `${plural(added, 'photo')} added` : 'Already on this work')
    return failed
  }
  return { sending, send }
}

function usePick(onPick: (files: File[]) => void) {
  const input = React.useRef<HTMLInputElement>(null)
  const toast = useToast()
  const field = (
    <input ref={input} type="file" accept={PHOTO_ACCEPT} multiple className="hidden" aria-hidden tabIndex={-1}
      onChange={(e) => {
        const files = [...(e.target.files ?? [])]
        e.target.value = ''
        if (files.length > MAX_PHOTOS) toast.error(`Only the first ${MAX_PHOTOS} photos were taken`)
        if (files.length) onPick(files.slice(0, MAX_PHOTOS))
      }} />
  )
  return { field, open: () => input.current?.click() }
}

/** "Add photos" on one piece of work. `icon`: only the camera, for a row of icon buttons. */
export function AddPhotosButton({ activityId, onAdded, icon, className }: { activityId: string; onAdded?: () => void; icon?: boolean; className?: string }) {
  const readOnly = useReadOnly()
  const { sending, send } = useAddPhotos()
  const pick = usePick((files) => { void send(activityId, files).then(() => onAdded?.()) })
  if (readOnly) return null
  return (
    <>
      <Button type="button" variant={icon ? 'ghost' : 'outline'} size={icon ? 'icon' : 'sm'} disabled={!!sending} onClick={pick.open}
        aria-label="Add photos" title="Add photos" className={cn(icon ? 'size-8 text-muted-foreground' : 'gap-1.5', className)}>
        <Camera className={cn('size-4', icon && sending && 'animate-pulse')} aria-hidden /> {!icon && (sending ? `Adding ${sending}` : 'Add photos')}
      </Button>
      {pick.field}
    </>
  )
}

/** Takes one photo off its work, after asking. `overlay`: a small bin on the corner of the picture. */
export function RemovePhotoButton({ activityId, photoId, onRemoved, overlay }: { activityId: string; photoId: string; onRemoved?: () => void; overlay?: boolean }) {
  const readOnly = useReadOnly()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [open, setOpen] = React.useState(false)
  const [reason, setReason] = React.useState('')
  const remove = useMutation({
    mutationFn: () => removeWorkPhoto(activityId, photoId, reason),
    onSuccess: () => {
      setOpen(false)
      toast.success('Photo removed')
      onRemoved?.()
      void queryClient.invalidateQueries()
    },
    onError: (err) => toast.error('Photo not removed', apiErrorMessage(err)),
  })
  if (readOnly) return null
  return (
    <>
      {overlay ? (
        <button type="button" aria-label="Remove photo" title="Remove photo" onClick={() => setOpen(true)}
          className="absolute top-1.5 right-1.5 flex size-8 items-center justify-center rounded-full bg-black/60 text-white hover:bg-destructive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <Trash2 className="size-4" aria-hidden />
        </button>
      ) : (
        <Button type="button" variant="ghost" size="sm" className="gap-1 text-muted-foreground hover:bg-destructive/10 hover:text-destructive" onClick={() => setOpen(true)}>
          <Trash2 className="size-4" aria-hidden /> Remove
        </Button>
      )}
      <Dialog open={open} onOpenChange={(o) => !remove.isPending && setOpen(o)}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Remove this photo?</DialogTitle>
            <DialogDescription>The client stops seeing it too. Reports already sent keep it.</DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`why-${photoId}`}>Why (optional)</Label>
            <Input id={`why-${photoId}`} value={reason} maxLength={300} placeholder="Wrong site" onChange={(e) => setReason(e.target.value)} />
          </div>
          <DialogFooter>
            <Button variant="outline" disabled={remove.isPending} onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="destructive" disabled={remove.isPending} onClick={() => remove.mutate()}>{remove.isPending ? 'Removing…' : 'Remove photo'}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

function Preview({ file, onRemove, disabled }: { file: File; onRemove: () => void; disabled?: boolean }) {
  const [url, setUrl] = React.useState<string>()
  React.useEffect(() => {
    const made = URL.createObjectURL(file)
    setUrl(made)
    return () => URL.revokeObjectURL(made)
  }, [file])
  return (
    <li className="relative size-16 overflow-hidden rounded-md border bg-muted">
      {url && <img src={url} alt={file.name} className="size-full object-cover" />}
      <button type="button" aria-label={`Remove ${file.name}`} disabled={disabled} onClick={onRemove}
        className="absolute top-0 right-0 flex size-7 items-center justify-center rounded-bl-md bg-black/60 text-white disabled:opacity-50">
        <X className="size-4" aria-hidden />
      </button>
    </li>
  )
}

/** Photos picked in a form, sent when the form is saved. */
export function PhotoPicker({ files, onChange, disabled }: { files: File[]; onChange: (files: File[]) => void; disabled?: boolean }) {
  const pick = usePick((more) => onChange([...files, ...more].slice(0, MAX_PHOTOS)))
  return (
    <div className="flex flex-col gap-2">
      <Button type="button" variant="outline" size="sm" className="gap-1.5 self-start" disabled={disabled} onClick={pick.open}>
        <Camera className="size-4" aria-hidden /> {files.length ? plural(files.length, 'photo') : 'Add photos'}
      </Button>
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {files.map((f, i) => <Preview key={`${f.name}-${f.lastModified}-${i}`} file={f} disabled={disabled} onRemove={() => onChange(files.filter((_, j) => j !== i))} />)}
        </ul>
      )}
      {pick.field}
    </div>
  )
}

/** Photos view: pick the photos and the work they show. */
export function AddSitePhotosButton({ projectId, siteId }: { projectId?: string; siteId?: string }) {
  const readOnly = useReadOnly()
  const [open, setOpen] = React.useState(false)
  if (readOnly) return null
  return (
    <>
      <Button type="button" size="sm" className="gap-1.5" onClick={() => setOpen(true)}><Camera className="size-4" aria-hidden /> Add photos</Button>
      {open && <SitePhotosDialog projectId={projectId} siteId={siteId} onClose={() => setOpen(false)} />}
    </>
  )
}

function SitePhotosDialog({ projectId, siteId, onClose }: { projectId?: string; siteId?: string; onClose: () => void }) {
  const names = useSiteNames()
  const work = useQuery({
    queryKey: ['work-for-photos', projectId, siteId],
    queryFn: () => fetchActivitiesApi({ project_id: projectId, site_id: siteId, limit: 50 }),
  })
  const [activityId, setActivityId] = React.useState('')
  const [files, setFiles] = React.useState<File[]>([])
  const { sending, send } = useAddPhotos()
  const items = work.data?.items ?? []
  const save = async () => {
    const failed = await send(activityId, files)
    if (failed.length) setFiles(failed)
    else onClose()
  }
  return (
    <Dialog open onOpenChange={(o) => !o && !sending && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Add site photos</DialogTitle>
          <DialogDescription>Clients see photos of a day once its report is approved.</DialogDescription>
        </DialogHeader>
        <div className="flex min-w-0 flex-col gap-4">
          <div className="flex min-w-0 flex-col gap-1.5">
            <Label htmlFor="photos-work">Which work do they show?</Label>
            {work.isError ? <p className="text-sm text-destructive">The work did not load. Close and try again.</p>
              : work.data && items.length === 0 ? <p className="text-sm text-muted-foreground">No work recorded yet. Record a site's day on Today first.</p>
              : (
                <select id="photos-work" value={activityId} disabled={!work.data || !!sending} onChange={(e) => setActivityId(e.target.value)}
                  className="h-9 w-full min-w-0 rounded-md border border-input bg-background px-2.5 text-sm shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                  <option value="">{work.data ? 'Pick the work' : 'Loading…'}</option>
                  {items.map((a) => (
                    <option key={a.id} value={a.id}>{[longDate(a.activity_date), a.work_type || a.narrative || 'Work', names.get(a.site_id)?.name].filter(Boolean).join(' · ')}</option>
                  ))}
                </select>
              )}
          </div>
          <PhotoPicker files={files} onChange={setFiles} disabled={!!sending} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={!!sending}>Cancel</Button>
          <Button onClick={() => void save()} disabled={!activityId || !files.length || !!sending}>{sending ? `Adding ${sending}` : 'Add'}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
