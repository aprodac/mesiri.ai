import * as React from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Bot, Eye, ShieldCheck } from 'lucide-react'
import { MesiriWordmark } from '@/components/brand/mesiri-logo'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { answerConsent, fetchConsent, type ConnectRequest } from '@/lib/ai-apps'
import { apiErrorMessage } from '@/lib/logo-upload'
import { usePageTitle } from '@/lib/page-title'

// AIC-01: "ChatGPT wants to look at Mesiri as you". An AI app's sign-in (/oauth/authorize) lands here; the person is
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
            <p>This link is not complete. Start again from the AI app: add Mesiri there and sign in.</p>
          ) : info.isLoading ? (
            <p className="text-muted-foreground">Checking…</p>
          ) : info.isError ? (
            <p role="alert">{apiErrorMessage(info.error)}</p>
          ) : info.data && !info.data.allowed ? (
            <p>
              AI apps are not switched on for {info.data.company || 'your company'}. Ask the Mesiri team to switch on
              “AI apps”, then try again.
            </p>
          ) : info.data ? (
            <>
              <p>
                <span className="font-semibold">{app}</span> will see Mesiri as{' '}
                <span className="font-semibold">{info.data.person}</span>
                {info.data.company && <> at <span className="font-semibold">{info.data.company}</span></>}: only what
                you can see yourself.
              </p>
              <ul className="flex flex-col gap-2 rounded-lg border p-3">
                <li className="flex gap-2">
                  <Eye className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span>It can look things up: today’s reports, materials and stock, labour, money, tasks.</span>
                </li>
                <li className="flex gap-2">
                  <ShieldCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span>
                    Read only: it cannot record or change anything. Updates still go on WhatsApp or here.
                  </span>
                </li>
              </ul>
              <p className="text-muted-foreground">
                You go back to <span className="font-medium text-foreground">{info.data.redirect_host}</span>. You
                can disconnect it any time in{' '}
                <Link to="/settings/ai-apps" className="underline">Settings › AI apps</Link>.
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
