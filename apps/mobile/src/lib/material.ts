import { get } from './api'
import { kept } from './kept'

// MOB-66: one material at one site, every movement with what was left after it (the dashboard's ledger route).

export interface Movement {
  id: string
  /** The delivery or use behind it; a correction names this one in ``reverses_movement_id``. */
  source_id: string | null
  direction: 'IN' | 'OUT'
  movement_reason: string
  quantity: string
  unit: string
  occurred_date: string
  notes: string | null
  /** The supplier, or the work it was used for. */
  context: string | null
  reverses_movement_id: string | null
  running_balance: string
}
export interface Movements {
  items: Movement[]
  total: number
  current_balance: string | null
  unit: string | null
}

export const MOVEMENTS_PAGE = 50
/** What the route gives at most in one go. */
export const MOVEMENTS_MOST = 200
/** The first page is kept on the phone for no signal. */
export const movementsQuery = (siteId: string, materialId: string, shown = MOVEMENTS_PAGE) => {
  const read = () => get<Movements>(`/materials/ledger/${siteId}/${materialId}`, { limit: shown })
  return { queryKey: ['stock', siteId, 'moves', materialId, shown], staleTime: 30_000, retry: false as const, queryFn: shown === MOVEMENTS_PAGE ? kept(`moves:${siteId}:${materialId}`, read) : read }
}

/** What the office may take back here: a delivery, a use or waste. A move between sites, a return and a count each
 * have their own way. */
export const canTakeBack = (x: Movement, corrected: Set<string | null>) =>
  !!x.source_id && !x.reverses_movement_id && !corrected.has(x.source_id) && ['RECEIVED', 'CONSUMED', 'WASTAGE'].includes(x.movement_reason)
