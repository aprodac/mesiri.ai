import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Bot, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState, PageError, PageHeader, Section } from '@/components/page/page-kit'
import { AiEntrySheet, EntryStatusChip } from '@/components/ai-entry-sheet'
import { Segmented } from '@/components/dpr-page'
import { useToast } from '@/components/ui/toast-notification'
import { disconnectAiApp, fetchAiApps } from '@/lib/ai-apps'
import { fetchAiEntries, setEntryMode, type EntryMode } from '@/lib/ai-entries'
import { useAuth } from '@/lib/AuthContext'
import { apiErrorMessage } from '@/lib/logo-upload'
import { usePageTitle } from '@/lib/page-title'
import { useUrlState } from '@/lib/url-state'

// AIC-01 / AIC-02: Settings › AI apps. The address to paste into ChatGPT, Claude or Gemini, how to add it in each, and the
// apps this person connected, each with Disconnect (stops it at its next call). Per person: everyone sees their own.
// AIC-06: their entries and what happened to each, and the company's choice: hold until accepted, or count at once.

const HOW = [
  { app: 'Claude', steps: 'Customize › Connectors › + Add › Add custom connector. Paste the address, Connect, sign in.' },
  { app: 'ChatGPT', steps: 'chatgpt.com/plugins › + › Add custom MCP server. Paste the address, choose OAuth, sign in.' },
  { app: 'Gemini CLI', steps: 'Add it under "mcpServers" in ~/.gemini/settings.json with "httpUrl": the address, then run /mcp auth mesiri.' },
]

function when(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : 'not yet'
}

export default function AiAppsPage() {
  usePageTitle('AI apps')
  const toast = useToast()
  const queryClient = useQueryClient()
  const apps = useQuery({ queryKey: ['ai-apps'], queryFn: fetchAiApps })
  const disconnect = useMutation({
    mutationFn: disconnectAiApp,
    onSuccess: () => {
      toast.success('Disconnected', 'That app can no longer see Mesiri.')
      void queryClient.invalidateQueries({ queryKey: ['ai-apps'] })
    },
    onError: (err) => toast.error('Could not disconnect', apiErrorMessage(err)),
  })

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      toast.success('Address copied', text)
    } catch {
      toast.error('Could not copy', text)
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4 pb-4 sm:px-2">
      <PageHeader title="AI apps" subtitle="Use Mesiri from ChatGPT, Claude or Gemini." />
      {apps.isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : apps.isError ? (
        <PageError message={apiErrorMessage(apps.error)} onRetry={() => void apps.refetch()} back={{ to: '/settings', label: 'Settings' }} />
      ) : !apps.data?.available || !apps.data.allowed ? (
        <EmptyState
          icon={Bot}
          title="AI apps are off for your company"
          about="Ask the Mesiri team to switch them on."
        />
      ) : (
        <>
          <Section title="Connect an app" note="It works as you, and asks first.">
            <div className="flex gap-2" data-guide="ai-apps.address">
              <Input readOnly value={apps.data.connect_url} aria-label="Mesiri's address for AI apps" />
              <Button variant="outline" onClick={() => copy(apps.data.connect_url)}>
                <Copy className="size-4" aria-hidden /> Copy
              </Button>
            </div>
            <ul className="mt-3 flex flex-col gap-2 text-sm">
              {HOW.map((h) => (
                <li key={h.app}>
                  <span className="font-semibold">{h.app}: </span>
                  <span className="text-muted-foreground">{h.steps}</span>
                </li>
              ))}
            </ul>
          </Section>
          <Entries />
          <Section title="Connected">
            {apps.data.apps.length === 0 ? (
              <p className="text-sm text-muted-foreground">No app connected yet.</p>
            ) : (
              <ul className="divide-y rounded-lg border" data-guide="ai-apps.list">
                {apps.data.apps.map((a) => (
                  <li key={a.id} className="flex items-center gap-3 px-4 py-3">
                    <Bot className="size-5 shrink-0 text-muted-foreground" aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold">{a.name}</span>
                      <span className="block text-sm text-muted-foreground">
                        Connected {when(a.connected_at)} · last used {when(a.last_used_at)}
                        {!a.can_record && ' · look up only: connect again to record'}
                      </span>
                    </span>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={disconnect.isPending}
                      onClick={() => disconnect.mutate(a.id)}
                    >
                      Disconnect
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </Section>
        </>
      )}
    </div>
  )
}

/** AIC-06: my entries from an AI app and what happened to each; the company's choice, for its admins; a way to the
 *  team's entries for those who check them. */
function Entries() {
  const { me } = useAuth()
  const toast = useToast()
  const queryClient = useQueryClient()
  const [entry, setEntry] = useUrlState<string>('entry', '')
  const entries = useQuery({ queryKey: ['ai-entries', 'mine'], queryFn: () => fetchAiEntries('mine') })
  const mode = useMutation({
    mutationFn: setEntryMode,
    onSuccess: (_, value) => {
      toast.success('Saved', value === 'hold' ? 'New entries wait until accepted.' : 'New entries count at once.')
      void queryClient.invalidateQueries({ queryKey: ['ai-entries'] })
    },
    onError: (err) => toast.error('Not saved', apiErrorMessage(err)),
  })
  const admin = ['ADMIN', 'OWNER', 'SUPER_ADMIN'].includes((me?.role ?? '').toUpperCase())
  const data = entries.data
  const current: EntryMode = mode.isPending ? mode.variables : (data?.mode ?? 'hold')

  return (
    <>
      <AiEntrySheet id={entry || null} onClose={() => setEntry('')} />
      {admin && data && (
        <Section title="Entries from the team" note={current === 'hold' ? 'Not in stock or reports until accepted.' : 'In stock and reports at once, checked after.'}>
          <Segmented<EntryMode>
            label="Entries from the team"
            value={current}
            onChange={(value) => { if (value !== current && !mode.isPending) mode.mutate(value) }}
            options={[{ value: 'hold', label: 'Hold until accepted' }, { value: 'count', label: 'Count at once' }]}
            guide="ai-apps.mode"
          />
        </Section>
      )}
      <Section
        title="My entries"
        action={data?.reviewer ? (
          <Button asChild variant="outline" size="sm"><Link to="/site/approvals?kind=ai_entry">Check the team's<ArrowRight className="size-3.5" /></Link></Button>
        ) : undefined}
      >
        {entries.isError ? (
          <p className="text-sm" role="alert">{apiErrorMessage(entries.error)}</p>
        ) : !data ? (
          <Skeleton className="h-16 w-full" />
        ) : data.items.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing sent from an AI app yet.</p>
        ) : (
          <ul className="divide-y overflow-hidden rounded-lg border" data-guide="ai-apps.entries">
            {data.items.map((e) => (
              <li key={e.id} data-record-id={e.id}>
                <button type="button" onClick={() => setEntry(e.id)} className="flex w-full flex-col gap-1.5 px-4 py-3 text-left hover:bg-muted sm:flex-row sm:items-center sm:gap-3">
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold">{e.title}</span>
                    <span className="block truncate text-sm text-muted-foreground">{e.reason ?? (e.summary || e.site)}</span>
                  </span>
                  <EntryStatusChip entry={e} className="w-fit shrink-0" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  )
}
