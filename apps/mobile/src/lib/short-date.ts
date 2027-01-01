// MOB-61: a date said short, no screen in here (checked by `npm run check`).

const HALF_A_YEAR = 183 * 86_400_000

/** "3 Jan", and "3 Jan 2025" when it is more than half a year away, where the day alone could be another year's. */
export function shortDate(iso: string, lang: string, now = Date.now()): string {
  const at = new Date(iso.length === 10 ? `${iso}T12:00:00` : iso)
  const far = Math.abs(at.getTime() - now) > HALF_A_YEAR
  return at.toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { day: 'numeric', month: 'short', ...(far ? { year: 'numeric' } : {}) })
}
