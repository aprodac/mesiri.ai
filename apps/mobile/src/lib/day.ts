import type { SiteDayDetail, SiteDayReport } from './mesiri'
import type { Words } from './i18n'
import type { Category } from '../theme'

// The site's day as the rows on Today: each says what was told, or that it is still to tell.
// Read from the site DPR page's own data (GET /dpr/site-days/{site}), drafts included, so what
// was said a minute ago on WhatsApp or in the app shows at once.

export type Section = 'labour' | 'work' | 'received' | 'used' | 'issues' | 'photos' | 'conditions'
export const SECTIONS: Section[] = ['labour', 'work', 'received', 'used', 'issues', 'photos', 'conditions']

export interface DayLine {
  section: Section
  /** Its kind, for its tile and its colour on the scale bar (the cue system). */
  cat: Category
  title: string
  detail: string
  /** The figure on its row: "14", "3.5 cum", "1 open". */
  figure: string | null
  tone: 'done' | 'todo' | 'warn'
}

export const SECTION_CATEGORY: Record<Section, Category> = {
  labour: 'people',
  work: 'work',
  received: 'material',
  used: 'material',
  issues: 'problem',
  photos: 'photo',
  conditions: 'weather',
}

const num = (v: string | null | undefined) => Number(v ?? 0) || 0

function trim(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/0+$/, '').replace(/\.$/, '')
}

/** "LABOUR_SHORTAGE" (an issue's type, as stored) as words: "Labour shortage". Anything else as it is. */
export function words(text: string | null | undefined): string {
  if (!text) return ''
  if (!/^[A-Z][A-Z0-9_]*$/.test(text)) return text
  const plain = text.toLowerCase().replace(/_/g, ' ')
  return plain.charAt(0).toUpperCase() + plain.slice(1)
}

/** "3.500" as "3.5". */
export function amount(value: string | number | null | undefined): string {
  const n = Number(value ?? 0)
  return Number.isFinite(n) ? trim(n) : String(value)
}

export function reportOf(day: SiteDayDetail): SiteDayReport {
  return day.report_with_drafts ?? day.report
}

export function sectionTitle(section: Section, t: Words): string {
  return {
    labour: t.attendance,
    work: t.workDone,
    received: t.materialsIn,
    used: t.materialsUsed,
    issues: t.problems,
    photos: t.photos,
    conditions: t.weather,
  }[section]
}

const WEATHER: Record<string, string> = {
  sunny: 'Sunny',
  cloudy: 'Cloudy',
  rainy: 'Rain',
  windy: 'Windy',
  extreme_heat: 'Very hot',
}

export function dayLines(day: SiteDayDetail, t: Words): DayLine[] {
  const report = reportOf(day)
  const lines: Omit<DayLine, 'cat'>[] = []
  const todo = (section: Section): Omit<DayLine, 'cat'> => ({ section, title: sectionTitle(section, t), detail: t.notToldYet, figure: null, tone: 'todo' })

  const labour = report.labour
  if (labour.headcount > 0) {
    const trades = labour.trades.map((x) => `${x.headcount} ${x.trade.replace(/_/g, ' ')}`).join(', ')
    lines.push({ section: 'labour', title: t.attendance, detail: trades || t.people(labour.headcount), figure: String(labour.headcount), tone: 'done' })
  } else lines.push(todo('labour'))

  const work = day.items.filter((i) => i.section === 'work')
  if (work.length) {
    const first = work[0]
    const q = first.quantities?.[0]
    const what = [first.title, q ? `${amount(q.quantity)} ${q.unit}` : null].filter(Boolean).join(' · ')
    lines.push({ section: 'work', title: t.workDone, detail: work.length > 1 ? `${first.title ?? ''} +${work.length - 1}` : first.title ?? what, figure: q ? `${amount(q.quantity)} ${q.unit}` : null, tone: 'done' })
  } else lines.push(todo('work'))

  for (const [section, field] of [
    ['received', 'received'],
    ['used', 'used'],
  ] as const) {
    const moved = report.materials.filter((m) => num(m[field]) > 0)
    if (moved.length) {
      const text = moved
        .slice(0, 2)
        .map((m) => `${trim(num(m[field]))} ${m.unit ?? ''} ${m.material_name ?? ''}`.replace(/\s+/g, ' ').trim())
        .join(', ')
      lines.push({ section, title: sectionTitle(section, t), detail: moved.length > 2 ? `${text} +${moved.length - 2}` : text, figure: String(moved.length), tone: 'done' })
    } else lines.push(todo(section))
  }

  const issues = day.items.filter((i) => i.section === 'issues')
  const open = day.day?.open_issues ?? 0
  if (issues.length || open) {
    const first = issues[0] ? words(issues[0].title) : null
    lines.push({
      section: 'issues',
      title: t.problems,
      detail: first || (open ? t.openProblems(open) : ''),
      figure: open ? t.openProblems(open) : String(issues.length),
      tone: open ? 'warn' : 'done',
    })
  } else lines.push(todo('issues'))

  const photos = day.day?.photos ?? report.evidence_count ?? 0
  lines.push(photos ? { section: 'photos', title: t.photos, detail: t.photosToday(photos), figure: String(photos), tone: 'done' } : todo('photos'))

  const c = report.conditions
  if (c.weather || c.site_working) {
    const working = c.site_working === 'half' ? 'Half day' : c.site_working === 'none' ? 'No work' : null
    lines.push({
      section: 'conditions',
      title: t.weather,
      detail: [c.weather ? WEATHER[c.weather] ?? c.weather : null, working, c.tomorrow_plan ? `Tomorrow: ${c.tomorrow_plan}` : null]
        .filter(Boolean)
        .join(' · '),
      figure: null,
      tone: 'done',
    })
  } else lines.push(todo('conditions'))

  return lines.map((l) => ({ ...l, cat: SECTION_CATEGORY[l.section] }))
}
