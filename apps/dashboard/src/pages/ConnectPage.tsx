import * as React from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Bot, Eye, PencilLine, ShieldCheck } from 'lucide-react'
import { MesiriWordmark } from '@/components/brand/mesiri-logo'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { answerConsent, fetchConsent, type ConnectRequest } from '@/lib/ai-apps'
import { apiErrorMessage } from '@/lib/logo-upload'
import { usePageTitle } from '@/lib/page-title'

// AIC-01 / AIC-02: "ChatGPT wants to use Mesiri as you" (look up and record). An AI app's sign-in (/oauth/authorize) lands here; the person is
// already signed in (RequireAuth sends them to the login and back). Allow gives the app a one-time code, Deny tells
// it no; either way the browser goes back to the app's own registered address, which the API checked.

const FIELDS = ['client_id', 'redirect_uri', 'code_challenge', 'code_challenge_method', 'state', 'scope'] as const

export default function ConnectPage() {
  usePageTitle('Connect an AI app')
  const { search } = useLocation()
  const request = React.useMemo(() => {
    const q = new URLSearchParams(search)
    return Object.fromEntries(FIELDS.map((f) => [f, q.get(f) ?? ''])) as ConnectRequest
  }, [search])
  const info = useQuery({
    queryKey: ['ai-connect', request.client_id, request.redirect_uri],
    queryFn: () => fetchConsent(request),
    enabled: !!request.client_id && !!request.redirect_uri,
    retry: false,
  })
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const answer = async (allow: boolean) => {
    setBusy(true)
    setError(null)
    try {
      window.location.assign(await answerConsent(request, allow))
    } catch (err) {
      setError(apiErrorMessage(err))
      setBusy(false)
    }
  }

  const app = info.data?.client_name || 'This app'
  return (
    <div className="flex min-h-svh items-center justify-center bg-muted/40 px-4 py-10">
      <Card className="w-full max-w-md" data-guide="connect.card">
        <CardHeader className="gap-3">
          <MesiriWordmark className="text-xl" />
          <CardTitle className="flex items-center gap-2 text-xl">
            <Bot className="size-5 text-muted-foreground" aria-hidden />
            {info.data ? `${app} wants to use Mesiri` : 'Connect an AI app'}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 text-sm">
          {!request.client_id || !request.redirect_uri ? (
            <p>This link is not complete. Start again from the AI app.</p>
          ) : info.isLoading ? (
            <p className="text-muted-foreground">Checking…</p>
          ) : info.isError ? (
            <p role="alert">{apiErrorMessage(info.error)}</p>
          ) : info.data && !info.data.allowed ? (
            <p>AI apps are off for {info.data.company || 'your company'}. Ask the Mesiri team.</p>
          ) : info.data ? (
            <>
              <p>
                <span className="font-semibold">{app}</span> will use Mesiri as{' '}
                <span className="font-semibold">{info.data.person}</span>
                {info.data.company && <> at <span className="font-semibold">{info.data.company}</span></>}.
              </p>
              <ul className="flex flex-col gap-2 rounded-lg border p-3">
                <li className="flex gap-2">
                  <Eye className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span>It can look up reports, materials, labour, money and tasks.</span>
                </li>
                <li className="flex gap-2">
                  <PencilLine className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span>It can record updates. It asks you before saving.</span>
                </li>
                <li className="flex gap-2">
                  <ShieldCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span>It sees and changes only what you can yourself.</span>
                </li>
              </ul>
              <p className="text-muted-foreground">
                Then back to <span className="font-medium text-foreground">{info.data.redirect_host}</span>.
              </p>
              <p className="text-muted-foreground">
                Disconnect it any time in <Link to="/settings/ai-apps" className="underline">Settings › AI apps</Link>.
              </p>
              {error && <p role="alert" className="text-destructive">{error}</p>}
              <div className="flex gap-2">
                <Button className="flex-1" disabled={busy} onClick={() => answer(true)} data-guide="connect.allow">
                  Allow
                </Button>
                <Button className="flex-1" variant="outline" disabled={busy} onClick={() => answer(false)}>
                  Deny
                </Button>
              </div>
            </>
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
