import { AS_ME, api } from './api'
import type { BillFile } from './bill-upload'

// AIC-06: entries the team sends from ChatGPT, Claude or Gemini, and their check in the office. The API:
// apps/whatsapp-assistant/src/ai_connector/entries_router.py. With the person's own login (AS_ME), as AI apps are:
// the sample company has none.

export type EntryStatus = 'pending' | 'saving' | 'unchecked' | 'accepted' | 'saved' | 'sent_back' | 'withdrawn' | 'refused'
export type EntryMode = 'hold' | 'count'

export interface AiEntry {
  id: string
  title: string
  status: EntryStatus
  status_words: string
  tone: 'wait' | 'ok' | 'bad' | 'off'
  /** In the records, stock and reports now. */
  counted: boolean
  project: string | null
  site: string | null
  person: string
  app: string
  /** A few words for a row. */
  summary: string
  lines: { label: string; value: string }[]
  /** The person's own words, as the AI app passed them on. */
  said: string | null
  flags: string[]
  error: string | null
  amount: string | null
  has_photo: boolean
  reason: string | null
  decided_by: string | null
  decided_at: string | null
  sent_at: string
  mine: boolean
  can_decide: boolean
  can_withdraw: boolean
  can_add_photo: boolean
  /** Accepted, with something the reviewer should know (its photo was not added). */
  note?: string | null
}

export interface AiEntries {
  items: AiEntry[]
  mode: EntryMode
  reviewer: boolean
}

export const ENTRY_LOOK: Record<AiEntry['tone'], string> = {
  wait: 'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-200',
  ok: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200',
  bad: 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200',
  off: 'bg-muted text-muted-foreground',
}

const at = (id: string) => `/ai-entries/${encodeURIComponent(id)}`

export async function fetchAiEntries(view: 'mine' | 'check' | 'done'): Promise<AiEntries> {
  return (await api.get<AiEntries>('/ai-entries', { ...AS_ME, params: { view } })).data
}
export async function fetchAiEntry(id: string): Promise<AiEntry> {
  return (await api.get<AiEntry>(at(id), AS_ME)).data
}
export async function fetchAiEntryPhoto(id: string): Promise<Blob> {
  return (await api.get<Blob>(`${at(id)}/photo`, { ...AS_ME, responseType: 'blob' })).data
}
export async function acceptAiEntry(id: string): Promise<AiEntry> {
  return (await api.post<AiEntry>(`${at(id)}/accept`, null, AS_ME)).data
}
export async function sendBackAiEntry(id: string, reason: string): Promise<AiEntry> {
  return (await api.post<AiEntry>(`${at(id)}/send-back`, { reason }, AS_ME)).data
}
export async function withdrawAiEntry(id: string): Promise<AiEntry> {
  return (await api.post<AiEntry>(`${at(id)}/withdraw`, null, AS_ME)).data
}
export async function seenAiEntry(id: string): Promise<AiEntry> {
  return (await api.post<AiEntry>(`${at(id)}/seen`, null, AS_ME)).data
}
export async function addAiEntryPhoto(id: string, file: BillFile): Promise<AiEntry> {
  return (await api.post<AiEntry>(`${at(id)}/photo`, file, AS_ME)).data
}
/** The company's choice: hold until accepted, or count at once and check after. Company admins only (the API checks). */
export async function setEntryMode(value: EntryMode): Promise<void> {
  await api.put('/company/settings', { key: 'ai_app_entries', value }, AS_ME)
}
