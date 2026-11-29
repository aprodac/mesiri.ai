import { AS_ME, api } from './api'

// AIC-01: Mesiri in ChatGPT, Claude and Gemini (read only). The API: apps/whatsapp-assistant/src/ai_connector/.
// Every call goes with the person's own login (AS_ME): connecting an app is about them, never the sample company.

export interface AiApp {
  id: string
  name: string
  connected_at: string | null
  last_used_at: string | null
  /** Made after writes came (AIC-02); an older one only looks things up until connected again. */
  can_record?: boolean
}

export interface AiApps {
  /** The connector is switched on on this server. */
  available: boolean
  /** The company's "AI apps" module is on. */
  allowed: boolean
  /** The address people paste into ChatGPT, Claude or Gemini. */
  connect_url: string
  can?: string
  apps: AiApp[]
}

export interface ConsentInfo {
  client_name: string
  redirect_host: string
  person: string
  company: string
  allowed: boolean
  can: string
}

/** The OAuth request's own fields, as /oauth/authorize handed them to /connect. */
export type ConnectRequest = Record<'client_id' | 'redirect_uri' | 'code_challenge' | 'code_challenge_method' | 'state' | 'scope', string>

export async function fetchAiApps(): Promise<AiApps> {
  return (await api.get<AiApps>('/me/ai-apps', AS_ME)).data
}

export async function disconnectAiApp(id: string): Promise<void> {
  await api.delete(`/me/ai-apps/${encodeURIComponent(id)}`, AS_ME)
}

export async function fetchConsent(req: ConnectRequest): Promise<ConsentInfo> {
  const params = { client_id: req.client_id, redirect_uri: req.redirect_uri }
  return (await api.get<ConsentInfo>('/oauth/consent', { ...AS_ME, params })).data
}

/** Allow or deny; answers the app's own address to send the browser to. */
export async function answerConsent(req: ConnectRequest, allow: boolean): Promise<string> {
  const res = await api.post<{ redirect_to: string }>('/oauth/consent', { ...req, allow }, AS_ME)
  return res.data.redirect_to
}
