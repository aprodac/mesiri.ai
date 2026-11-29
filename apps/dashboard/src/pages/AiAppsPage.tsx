import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState, PageError, PageHeader, Section } from '@/components/page/page-kit'
import { useToast } from '@/components/ui/toast-notification'
import { disconnectAiApp, fetchAiApps } from '@/lib/ai-apps'
import { apiErrorMessage } from '@/lib/logo-upload'
import { usePageTitle } from '@/lib/page-title'

// AIC-01: Settings › AI apps. The address to paste into ChatGPT, Claude or Gemini, how to add it in each, and the
// apps this person connected, each with Disconnect (stops it at its next call). Per person: everyone sees their own.

const HOW = [
  { app: 'Claude', steps: 'Settings › Connectors › Add custom connector. Paste the address, then Connect and sign in.' },
  { app: 'ChatGPT', steps: 'Settings › Apps & Connectors › Advanced: turn on Developer mode. Then Create, paste the address, choose OAuth, and sign in.' },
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
      <PageHeader title="AI apps" subtitle="Look things up in Mesiri from ChatGPT, Claude or Gemini. Read only for now." />
      {apps.isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : apps.isError ? (
        <PageError message={apiErrorMessage(apps.error)} onRetry={() => void apps.refetch()} back={{ to: '/settings', label: 'Settings' }} />
      ) : !apps.data?.available || !apps.data.allowed ? (
        <EmptyState
          icon={Bot}
          title="AI apps are not switched on for your company"
          about="Ask the Mesiri team to switch on “AI apps”. Then you can ask ChatGPT, Claude or Gemini about your sites."
        />
      ) : (
        <>
          <Section title="Connect an app" note="It sees only what you can see in Mesiri, and cannot change anything.">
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
