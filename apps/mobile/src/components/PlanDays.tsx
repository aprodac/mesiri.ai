import * as React from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { buzz } from '../lib/buzz'
import { useWords } from '../lib/i18n'
import { ApiError } from '../lib/api'
import { changeActivity, scheduleQuery, type Activity, type PlanChange } from '../lib/work'
import { colors, family, font, radius, space } from '../theme'
import { dayAfter } from './AskParts'
import { Field } from './FormBits'
import { AskFirst } from './TakeBack'
import { useShortDate } from './WorkRows'
import { Button, Card, Notice } from './ui'

// MOB-70: a work's days in the plan, for who plans. The server says what else moves before anything is saved. Live, never
// queued: the plan may have changed since.

export function PlanDays({ projectId, a, today }: { projectId: string; a: Activity; today: string }) {
  const { t } = useWords()
  const p = t.plan
  const client = useQueryClient()
  const date = useShortDate()
  const [open, setOpen] = React.useState(false)
  const [start, setStart] = React.useState(a.start ?? today)
  const [end, setEnd] = React.useState(a.end ?? dayAfter(today, a.milestone ? 0 : 6))
  const days = a.milestone ? { start } : { start, end }
  const same = start === a.start && end === a.end
  const keep = (c: PlanChange) => {
    client.setQueryData(scheduleQuery(projectId).queryKey, c.schedule)
    void client.invalidateQueries({ queryKey: ['schedule'] })
    void client.invalidateQueries({ queryKey: ['office'] })
  }
  const look = useMutation({ mutationFn: () => changeActivity(projectId, a.id, { ...days, preview: true }), retry: false, networkMode: 'always' })
  const save = useMutation({
    mutationFn: () => changeActivity(projectId, a.id, days),
    retry: false,
    networkMode: 'always',
    onError: () => buzz('wrong'),
    onSuccess: (c) => {
      buzz('saved')
      keep(c)
      look.reset()
      setOpen(false)
    },
  })
  const changed = (set: () => void) => {
    set()
    look.reset()
    save.reset()
  }
  const begin = () => {
    setStart(a.start ?? today)
    setEnd(a.end ?? dayAfter(today, a.milestone ? 0 : 6))
    look.reset()
    save.reset()
    setOpen(true)
  }
  // The start carries the end with it, so the work stays as long as it was; the end alone makes it longer or shorter.
  const moveStart = (by: number) => changed(() => (setStart(dayAfter(start, by)), setEnd(dayAfter(end, by))))
  const moveEnd = (by: number) => changed(() => setEnd(dayAfter(end, by) < start ? start : dayAfter(end, by)))
  const row = (label: string, value: string, move: (by: number) => void) => (
    <Field label={label}>
      <View style={styles.row}>
        {[-7, -1].map((n) => <Step key={n} label={label} by={n} onPress={() => move(n)} />)}
        <Text style={styles.day}>{date(value)}</Text>
        {[1, 7].map((n) => <Step key={n} label={label} by={n} onPress={() => move(n)} />)}
      </View>
    </Field>
  )
  const refused = save.error ?? look.error
  const seen = look.data
  if (!open)
    return (
      <View style={{ gap: space.xs }}>
        {a.done ? null : <Button small kind="text" label={a.start ? p.change : p.give} onPress={begin} style={{ alignSelf: 'flex-start' }} />}
        {a.done ? (
          <AskFirst label={p.reopen} ask={p.reopenAsk} yes={p.reopenYes} run={async () => keep(await changeActivity(projectId, a.id, { done: false }))} />
        ) : (
          <AskFirst label={p.finish1} ask={p.finishAsk} yes={p.finishYes} run={async () => keep(await changeActivity(projectId, a.id, { done: true }))} />
        )}
      </View>
    )
  return (
    <Card style={{ padding: space.lg, gap: space.md }}>
      {row(a.milestone ? p.on : p.starts, start, moveStart)}
      {a.milestone ? null : row(p.ends, end, moveEnd)}
      {refused ? <Notice text={refused instanceof ApiError ? refused.message : t.couldNotLoad} /> : null}
      {seen ? (
        <View style={{ gap: space.xs }}>
          <Text style={font.strong}>{seen.moved.length ? p.alsoMoves : p.nothingElse}</Text>
          {seen.moved.map((m) => (
            <Text key={m.id} style={font.body}>{`${m.name}: ${date(m.start)} – ${date(m.end)}`}</Text>
          ))}
          {seen.finish_moves ? <Text style={[font.body, seen.finish_moves > 0 && { color: colors.warn }]}>{seen.finish_moves > 0 ? p.later(seen.finish_moves) : p.sooner(-seen.finish_moves)}</Text> : null}
        </View>
      ) : null}
      <View style={styles.two}>
        <Button kind="secondary" label={t.back} disabled={save.isPending} onPress={() => setOpen(false)} style={{ flex: 1 }} />
        {seen ? (
          <Button kind="primary" label={p.save} busy={save.isPending} disabled={save.isPending} onPress={() => save.mutate()} style={{ flex: 2 }} />
        ) : (
          <Button kind="primary" label={p.look} busy={look.isPending} disabled={look.isPending || same} onPress={() => look.mutate()} style={{ flex: 2 }} />
        )}
      </View>
    </Card>
  )
}

function Step({ label, by, onPress }: { label: string; by: number; onPress: () => void }) {
  const text = `${by > 0 ? '+' : '−'}${Math.abs(by)}`
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${label}: ${text}`} onPress={onPress} style={({ pressed }) => [styles.step, pressed && { backgroundColor: colors.sand }]}>
      <Text style={font.figure}>{text}</Text>
    </Pressable>
  )
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  step: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center', borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card },
  day: { flex: 1, textAlign: 'center', fontFamily: family.display, fontSize: 20, color: colors.ink },
  two: { flexDirection: 'row', gap: space.sm },
})
