import { get, put } from './api'
import { kept } from './kept'

// MOB-71: what comes back to be used again (plates, props, pipes, tools), site by site, from stock: the dashboard's
// "Shuttering & tools" (equipment/router.py /returnables). The office says which kinds of material those are.

export interface Returnable {
  material_id: string
  name: string
  unit: string
  total: string
  lost: string
  sites: { site_id: string; site_name: string | null; project_name: string | null; held: string; lost: string }[]
}
export interface ReturnableKind {
  id: string
  name: string
  parent_id: string | null
  parent_name: string | null
  returnable: boolean
  via_parent: boolean
}
export const toolsQuery = (user: string) => ({
  queryKey: ['tools', user],
  staleTime: 60_000,
  queryFn: kept(`tools:${user}`, () => get<{ items: Returnable[]; categories: ReturnableKind[] }>('/equipment/returnables')),
})
export const markKind = (id: string, returnable: boolean) => put<unknown>(`/equipment/returnables/categories/${id}`, { returnable })
