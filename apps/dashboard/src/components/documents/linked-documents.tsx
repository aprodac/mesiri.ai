import * as React from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileText, FolderOpen, Upload, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useToast } from '@/components/ui/toast-notification'
import {
  documentError, fetchDocument, fetchDocuments, FOLDER_NAMES, MAX_UPLOAD_BYTES, updateDocument, uploadDocument,
  type DocumentLink, type Folder, type ProjectDocument,
} from '@/lib/documents'
import { useReadOnly } from '@/lib/trial'

// DOC-03: the papers of one thing (a schedule activity, a work order), from the project's Documents: open one, add a
// file straight onto it, or put one already kept on it. Always the current revision. The API leaves out what this
// person may not see.

const nameOf = (d: ProjectDocument) => [d.number, d.title !== d.number ? d.title : null].filter(Boolean).join(' · ')

export function LinkedDocuments({ projectId, link, folder, title }: { projectId: string; link: DocumentLink; folder?: Folder; title: string }) {
  const toast = useToast()
  const qc = useQueryClient()
  const readOnly = useReadOnly()
  const [picking, setPicking] = React.useState(false)
  const input = React.useRef<HTMLInputElement>(null)
  const where = Object.fromEntries(Object.entries(link).filter(([, v]) => v)) as Record<string, string>
  const key = Object.keys(where)[0] as keyof DocumentLink
  const query = useQuery({ queryKey: ['documents', projectId, 'linked', where], queryFn: () => fetchDocuments(projectId, where) })
  const all = useQuery({ queryKey: ['documents', projectId, 'all'], queryFn: () => fetchDocuments(projectId), enabled: picking })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['documents', projectId] }); qc.invalidateQueries({ queryKey: ['project-start'] }) }

  const add = useMutation({
    mutationFn: (file: File) => uploadDocument(projectId, file, { ...where, ...(folder ? { folder } : {}) }),
    onSuccess: (d) => { toast.success(`Kept: ${nameOf(d)}`); refresh() },
    onError: (e) => toast.error('Not kept', documentError(e)),
  })
  const put = useMutation({
    mutationFn: (x: { id: string; on: boolean }) => updateDocument(x.id, { [key]: x.on ? where[key] : null }),
    onSuccess: (_, x) => { toast.success(x.on ? 'Added here' : 'Taken off here; still in Documents'); setPicking(false); refresh() },
    onError: (e) => toast.error('Not changed', documentError(e)),
  })
  const open = useMutation({
    // The tab opens on the tap itself; a browser blocks one opened after the link has come back.
    mutationFn: async (x: { id: string; tab: Window | null }) => {
      try {
        const { url } = await fetchDocument(x.id)
        if (!url) throw new Error('no file')
        if (x.tab) x.tab.location.href = url
        else window.location.assign(url)
      } catch (e) {
        x.tab?.close()
        throw e
      }
    },
    onError: (e) => toast.error('Did not open', documentError(e)),
  })

  const docs = query.data?.documents ?? []
  const manage = !!query.data?.can_manage && !readOnly
  const others = (all.data?.documents ?? []).filter((d) => !docs.some((x) => x.id === d.id))

  return (
    <div className="flex flex-col gap-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="flex items-center gap-1.5 font-medium"><FolderOpen className="size-4 text-muted-foreground" /> {title}</h3>
        {!readOnly && (
          <span className="ml-auto flex gap-1.5">
            <input ref={input} type="file" hidden accept=".pdf,.jpg,.jpeg,.png,.heic,.docx,.xlsx,.dwg" onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (!f) return
              if (f.size > MAX_UPLOAD_BYTES) toast.error(`${f.name} is over 25 MB`)
              else add.mutate(f)
            }} />
            <Button type="button" size="sm" variant="outline" disabled={add.isPending} onClick={() => input.current?.click()} className="gap-1.5"><Upload className="size-3.5" /> {add.isPending ? 'Keeping…' : 'Add a file'}</Button>
            {manage && <Button type="button" size="sm" variant="ghost" onClick={() => setPicking((v) => !v)}>{picking ? 'Close' : 'Pick one kept'}</Button>}
          </span>
        )}
      </div>

      {picking && (
        <ul className="max-h-48 divide-y overflow-y-auto rounded-lg border">
          {others.map((d) => (
            <li key={d.id}>
              <button type="button" disabled={put.isPending} onClick={() => put.mutate({ id: d.id, on: true })} className="flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-muted/40">
                <span className="min-w-0 flex-1 truncate">{nameOf(d)}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{d.revision ? `rev ${d.revision} · ` : ''}{FOLDER_NAMES[d.folder]}</span>
              </button>
            </li>
          ))}
          {all.isSuccess && !others.length && <li className="px-3 py-3 text-muted-foreground">Nothing else is kept yet.</li>}
          {all.isPending && <li className="px-3 py-3 text-muted-foreground">Loading…</li>}
          {all.isError && <li className="px-3 py-3 text-destructive">The documents did not load.</li>}
        </ul>
      )}

      {query.isError ? <p className="text-destructive">The documents did not load.</p>
        : query.isPending ? <p className="text-muted-foreground">Loading…</p>
        : docs.length === 0 ? <p className="text-muted-foreground">None yet.</p> : (
          <ul className="divide-y rounded-lg border">
            {docs.map((d) => (
              <li key={d.id} className="flex items-center gap-2 px-3 py-1.5">
                <FileText className="size-4 shrink-0 text-muted-foreground" />
                <button type="button" onClick={() => open.mutate({ id: d.id, tab: window.open('', '_blank') })} className="min-w-0 flex-1 truncate text-left text-primary-ink hover:underline">{nameOf(d)}</button>
                <span className="shrink-0 text-xs text-muted-foreground">{d.revision ? `rev ${d.revision}` : FOLDER_NAMES[d.folder]}</span>
                {manage && <button type="button" disabled={put.isPending} aria-label={`Take ${nameOf(d)} off here`} title="Take off here (stays in Documents)" onClick={() => put.mutate({ id: d.id, on: false })} className="rounded p-1 text-muted-foreground hover:bg-muted"><X className="size-3.5" /></button>}
              </li>
            ))}
          </ul>
        )}
      <Link to={`/planning/documents?project=${projectId}`} className="w-fit text-xs text-primary-ink hover:underline">All documents</Link>
    </div>
  )
}
