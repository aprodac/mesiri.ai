import { get, request } from './api'

// MOB-64: one person of the register with the phone number, and those who left. Read when asked for and not kept on the
// phone: what the phone keeps of the register (crew.ts) has no numbers. Wages are not shown here; they stay on the
// dashboard.

export interface Person {
  id: string
  name: string
  trade: string | null
  contractor: string | null
  phone: string | null
  status: string
}

const pick = ({ id, name, trade, contractor, phone, status }: Person): Person => ({ id, name, trade, contractor, phone, status })
const list = async (params: Record<string, string | number>) => (await get<{ items: Person[] }>('/labour/workers', { limit: 200, ...params })).items.map(pick)

export const peopleWhoLeft = { queryKey: ['workers', 'left'], staleTime: 60_000, queryFn: () => list({ status: 'inactive' }) }
/** There is no route for one person: found among those of the same name. */
export const personQuery = (id: string, name: string) => ({ queryKey: ['workers', 'one', id], staleTime: 30_000, retry: false as const, queryFn: async () => (await list({ search: name })).find((p) => p.id === id) ?? null })

/** Only what changed is sent: a change made elsewhere meanwhile is not written over. */
export const savePerson = (id: string, change: Partial<Pick<Person, 'name' | 'trade' | 'phone' | 'status'>>) => request<Person>('PATCH', `/labour/workers/${id}`, { json: change })
