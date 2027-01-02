/** "3/12/2027", "3-12-27" or "3.12.2027" (day first) as YYYY-MM-DD; null when it is not a day. */
export function dayTyped(text: string): string | null {
  const m = /^\s*(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{2}|\d{4})\s*$/.exec(text)
  if (!m) return null
  const [d, month, y] = [Number(m[1]), Number(m[2]), Number(m[3]) + (m[3].length === 2 ? 2000 : 0)]
  const at = new Date(Date.UTC(y, month - 1, d))
  return at.getUTCMonth() === month - 1 && at.getUTCDate() === d ? at.toISOString().slice(0, 10) : null
}
