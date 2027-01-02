import * as React from 'react'
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { ChevronRight, Plus } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { amount } from '../../src/lib/day'
import { useSite } from '../../src/lib/session'
import { scheduleQuery, type PlanLine } from '../../src/lib/work'
import { PlanDays } from '../../src/components/PlanDays'
import { Progress, useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Card, Label, Loading, Notice, Screen, SectionHead } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-18: one activity of the plan: how far, how far it should be, and its BOQ lines. A tap on a line tells work
// done on it, with the plan's own name and unit, so it lands on that line. MOB-70: who plans changes its days here.

export default function ActivityPage() {
  const { t } = useWords()
  const router = useRouter()
  const date = useShortDate()
  const { id } = useLocalSearchParams<{ id: string }>()
  const { current } = useSite()
  const schedule = useQuery({ ...scheduleQuery(current?.project.id ?? ''), enabled: !!current })
  const a = schedule.data?.activities.find((x) => x.id === id)
  const w = t.work
  const tell = (line?: PlanLine) => router.push({ pathname: '/form/[kind]', params: { kind: 'work', ...(line ? { work: line.work, unit: line.unit } : a ? { work: a.name } : {}) } })
  return (
    <Screen>
      <BackHeader cat="work" title={a?.name ?? w.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <ScrollView contentContainerStyle={styles.body}>
        {schedule.isLoading ? <Loading label={t.loading} /> : null}
        {schedule.isError || (schedule.isSuccess && !a) ? <Notice text={t.couldNotLoad} /> : null}
        {a ? (
          <>
            <Card style={{ padding: space.lg, gap: space.md }}>
              <Label style={a.state === 'late' || a.state === 'behind' ? { color: colors.warn } : undefined}>{a.state === 'late' && a.days_late ? w.lateBy(a.days_late) : w.state[a.state]}</Label>
              <Progress value={a.progress} expected={a.expected} warn={a.state === 'late' || a.state === 'behind'} />
              <Text style={font.body}>
                {[a.progress !== null ? w.percent(Math.round(a.progress)) : null, a.expected !== null ? w.shouldBe(Math.round(a.expected)) : null].filter(Boolean).join(' · ')}
              </Text>
              <Text style={font.small}>{[a.start && a.end ? `${date(a.start)} – ${date(a.end)}` : null, a.assigned_to ? w.byWhom(a.assigned_to) : null].filter(Boolean).join(' · ')}</Text>
            </Card>
            {schedule.data?.can_edit && current ? <PlanDays key={a.id} projectId={current.project.id} a={a} today={schedule.data.today} /> : null}
            {a.issues?.length ? (
              <View style={{ gap: space.sm }}>
                <SectionHead label={w.holdsUp} count={a.issues.length} />
                {a.issues.map((i) => (
                  <Notice key={i.id} text={i.what} />
                ))}
              </View>
            ) : null}
            {a.lines.length ? (
              <View style={{ gap: space.sm }}>
                <SectionHead label={w.lines} count={a.lines.length} />
                <Card>
                  {a.lines.map((l, i) => {
                    const left = Math.max(0, Number(l.planned_quantity) - Number(l.done_quantity))
                    return (
                      <Pressable key={l.id} accessibilityRole="button" accessibilityLabel={`${w.tellDone}: ${l.work}`} onPress={() => tell(l)} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                        <View style={{ flex: 1, minWidth: 0, gap: 5 }}>
                          <Text style={font.strong}>{l.work}</Text>
                          <Progress value={l.progress} />
                          <Text style={font.tiny}>
                            {amount(l.done_quantity)} / {amount(l.planned_quantity)} {l.unit}
                            {left > 0 ? ` · ${w.left(`${amount(left)} ${l.unit}`)}` : ''}
                          </Text>
                        </View>
                        <ChevronRight size={18} color={colors.ink} />
                      </Pressable>
                    )
                  })}
                </Card>
              </View>
            ) : null}
            <Button kind="accent" label={w.tellDone} icon={<Plus size={20} color={colors.onBrand} strokeWidth={2.4} />} onPress={() => tell(a.lines.length === 1 ? a.lines[0] : undefined)} />
          </>
        ) : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 64, paddingHorizontal: 14, paddingVertical: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
