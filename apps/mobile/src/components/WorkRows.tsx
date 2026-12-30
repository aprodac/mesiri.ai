import * as React from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useWords } from '../lib/i18n'
import type { Activity, Issue, Task } from '../lib/work'
import { words } from '../lib/day'
import { CategoryTile, TimeChip, type Urgency } from './ui'
import { category, colors, family, font, space } from '../theme'

// MOB-18: the rows of the Work tab, shared with Today.

/** "3 Jan" in the person's language. */
export function useShortDate(): (iso: string) => string {
  const { lang } = useWords()
  return React.useCallback((iso) => new Date(iso.length === 10 ? `${iso}T12:00:00` : iso).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { day: 'numeric', month: 'short' }), [lang])
}

/** How far, with a tick where it should be by today. */
export function Progress({ value, expected, warn }: { value: number | null; expected?: number | null; warn?: boolean }) {
  return (
    <View style={styles.bar}>
      <View style={[styles.fill, { width: `${Math.min(100, value ?? 0)}%`, backgroundColor: warn ? colors.danger : category.work.fg }]} />
      {expected ? <View style={[styles.tick, { left: `${Math.min(99, expected)}%` }]} /> : null}
    </View>
  )
}

const STATE_CHIP: Record<string, Urgency> = { late: 'overdue', behind: 'open', on_track: 'tomorrow', not_started: 'tomorrow' }

export function ActivityRow({ a, first }: { a: Activity; first?: boolean }) {
  const { t } = useWords()
  const router = useRouter()
  const date = useShortDate()
  const w = t.work
  const behind = a.state === 'late' || a.state === 'behind'
  const detail = [a.progress !== null ? w.percent(Math.round(a.progress)) : null, behind && a.expected !== null ? w.shouldBe(Math.round(a.expected)) : null, a.end ? w.until(date(a.end)) : null].filter(Boolean).join(' · ')
  const chip = a.state === 'late' && a.days_late ? w.lateBy(a.days_late) : w.state[a.state]
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${a.name}. ${chip}. ${detail}`} onPress={() => router.push({ pathname: '/activity/[id]', params: { id: a.id } })} style={({ pressed }) => [styles.row, !first && styles.line, pressed && { backgroundColor: colors.sand }]}>
      <CategoryTile cat="work" size={36} />
      <View style={styles.main}>
        <View style={styles.top}>
          <Text style={styles.name} numberOfLines={2}>
            {a.name}
          </Text>
          <TimeChip urgency={STATE_CHIP[a.state] ?? 'tomorrow'} label={chip.toUpperCase()} />
        </View>
        <Progress value={a.progress} expected={a.expected} warn={behind} />
        <Text style={font.tiny}>{detail}</Text>
      </View>
    </Pressable>
  )
}

/** Late, due today, or its day. */
export function useDue(today: string): (task: Task) => { urgency: Urgency; label: string } {
  const { t } = useWords()
  const date = useShortDate()
  return (task) =>
    task.overdue
      ? { urgency: 'overdue', label: t.work.lateBy(task.days_late).toUpperCase() }
      : task.due_date === today
        ? { urgency: 'today', label: t.work.dueToday.toUpperCase() }
        : { urgency: 'tomorrow', label: (task.due_date ? t.work.due(date(task.due_date)) : t.work.noDue).toUpperCase() }
}

export function TaskRow({ task, today, first, given }: { task: Task; today: string; first?: boolean; /** One the person gave: says who has it. */ given?: boolean }) {
  const { t } = useWords()
  const router = useRouter()
  const due = useDue(today)(task)
  const state = task.status === 'blocked' ? `${t.work.stuck}: ${task.blocked_reason ?? ''}` : task.status === 'doing' ? t.work.started : null
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${task.title}. ${due.label}`} onPress={() => router.push({ pathname: '/task/[id]', params: { id: task.id } })} style={({ pressed }) => [styles.row, !first && styles.line, pressed && { backgroundColor: colors.sand }]}>
      <CategoryTile cat={task.kind === 'snag' ? 'problem' : 'work'} size={36} />
      <View style={styles.main}>
        <Text style={styles.name} numberOfLines={2}>
          {task.title}
        </Text>
        <Text style={font.tiny} numberOfLines={1}>
          {[task.kind === 'snag' ? t.work.snag : null, given ? task.assigned_to ?? t.work.nobody : null, state, task.site_name ?? task.project_name, task.place_name].filter(Boolean).join(' · ')}
        </Text>
      </View>
      <TimeChip urgency={due.urgency} label={due.label} />
    </Pressable>
  )
}

export function ProblemRow({ issue, first }: { issue: Issue; first?: boolean }) {
  const { t } = useWords()
  const router = useRouter()
  const date = useShortDate()
  const serious = issue.severity === 'HIGH' || issue.severity === 'CRITICAL'
  return (
    <Pressable accessibilityRole="button" onPress={() => router.push({ pathname: '/problem/[id]', params: { id: issue.id } })} style={({ pressed }) => [styles.row, !first && styles.line, pressed && { backgroundColor: colors.sand }]}>
      <CategoryTile cat="problem" size={36} />
      <View style={styles.main}>
        <Text style={styles.name} numberOfLines={2}>
          {issue.narrative || words(issue.issue_type)}
        </Text>
        <Text style={font.tiny}>
          {words(issue.issue_type)} · {t.work.since(date(issue.occurred_at))}
        </Text>
      </View>
      {serious ? <TimeChip urgency="overdue" label={words(issue.severity).toUpperCase()} /> : null}
    </Pressable>
  )
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 68, paddingHorizontal: space.md, paddingVertical: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  main: { flex: 1, minWidth: 0, gap: 5 },
  top: { flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', gap: 8 },
  name: { fontFamily: family.display, fontSize: 17, lineHeight: 21, letterSpacing: 0.2, color: colors.ink, flexShrink: 1 },
  bar: { height: 6, backgroundColor: colors.lineSoft, borderRadius: 3 },
  fill: { height: 6, borderRadius: 3 },
  tick: { position: 'absolute', top: -2, width: 2, height: 10, backgroundColor: colors.solid },
})
