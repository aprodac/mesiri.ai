import * as React from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { FolderArchive } from 'lucide-react'
import { DprSection } from '@/components/dpr-page'
import { Hint } from '@/components/hint'
import { ActionButton } from '@/components/page/action-button'
import { Button } from '@/components/ui/button'
import { useToast } from '@/components/ui/toast-notification'
import { downloadHandoverPack, fetchHandoverPack } from '@/lib/closeout'
import { downloadBlob } from '@/lib/export'
import { apiErrorMessage } from '@/lib/logo-upload'
import { cn } from '@/lib/utils'

// DOC-07: what the client gets at handover, as one ZIP: the current drawings, approvals, test reports and warranties in
// Documents, site photos by room, and the quality record. An empty folder is shown, so it is filled before the download.

const NAMES = { drawing: 'Drawings', approval: 'Approvals', test_report: 'Test reports', handover: 'Warranties and handover' } as const

export function HandoverPackCard({ projectId, projectName, date }: { projectId: string; projectName: string; date: string }) {
  const toast = useToast()
  const [busy, setBusy] = React.useState(false)
  const q = useQuery({ queryKey: ['handover-pack', projectId], queryFn: () => fetchHandoverPack(projectId), retry: false })
  if (q.isError) {
    return (
      <DprSection icon={FolderArchive} title="Handover pack">
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          Could not be loaded. <Button size="sm" variant="outline" onClick={() => q.refetch()}>Try again</Button>
        </p>
      </DprSection>
    )
  }
  const d = q.data
  if (!d) return null
  const download = async () => {
    setBusy(true)
    try {
      const { blob, filename } = await downloadHandoverPack(projectId, projectName, date)
      downloadBlob(filename, blob)
    } catch (err) {
      toast.error('Could not make the pack', apiErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  const row = 'flex items-center justify-between gap-3 px-3 py-2.5 text-sm'
  return (
    <DprSection icon={FolderArchive} title="Handover pack" meta="for the client">
      <div data-guide="closeout.pack" className="overflow-hidden rounded-xl border bg-card shadow-xs">
        <ul className="divide-y divide-border/60">
          {d.folders.map((f) => (
            <li key={f.key} className={row}>
              <span>{NAMES[f.key]}</span>
              {f.count ? (
                <span className="tabular-nums">{f.count} {f.count === 1 ? 'file' : 'files'}</span>
              ) : (
                <Link to={`/planning/documents?project=${projectId}`} className="text-xs font-semibold text-draft hover:underline">None yet: add</Link>
              )}
            </li>
          ))}
          <li className={row}>
            <span className="inline-flex items-center gap-1">
              Site photos <Hint title="Site photos" text="Photos on work from approved site reports, in a folder for each room. The newest 20 of a room go in." />
            </span>
            <span className={cn('text-right tabular-nums', !d.photos && 'text-muted-foreground')}>
              {d.photos ? `${d.photos} ${d.photos === 1 ? 'photo' : 'photos'}, ${d.rooms} ${d.rooms === 1 ? 'room' : 'rooms'}${d.more_photos ? `, ${d.more_photos} left out` : ''}` : 'None yet'}
            </span>
          </li>
          <li className={row}>
            <span className="inline-flex items-center gap-1">
              Quality record <Hint title="Quality record" text="Every check and cube test as recorded, also a result under the grade or a check nobody has passed." />
            </span>
            <span className={cn('text-right tabular-nums', (d.checks_passed < d.checks || d.cubes_passed < d.cubes) && 'text-draft')}>
              {d.checks ? `${d.checks_passed} of ${d.checks} checks` : 'No checks'}, {d.cubes ? `${d.cubes_passed} of ${d.cubes} cubes passed` : 'no cube tests'}
            </span>
          </li>
        </ul>
        <div className="flex flex-wrap items-center gap-2 border-t bg-muted/40 px-3 py-2.5">
          <ActionButton kind="download" onClick={download} disabled={busy || d.too_big}>{busy ? 'Preparing…' : 'Download ZIP'}</ActionButton>
          <span className="text-xs text-muted-foreground">{d.too_big ? 'Over 300 MB: download from Documents.' : 'No costs, contracts or restricted papers.'}</span>
        </div>
      </div>
    </DprSection>
  )
}
