import * as React from 'react'
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { ListTodo, Plus } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { todayFor, useSession, useSite } from '../../src/lib/session'
import { givenTasksQuery, myTasksQuery, openIssuesQuery, scheduleQuery, weekPlan } from '../../src/lib/work'
import { ActivityRow, ProblemRow, TaskRow } from '../../src/components/WorkRows'
import { Button, Card, Loading, Notice, PageHero, Screen, SectionHead } from '../../src/components/ui'
import { colors, space } from '../../src/theme'

// MOB-18: Work: what this site does this week (the office's schedule), the person's own tasks, the problems still
// open. One yellow action: tell work done. MOB-38: and what the person gave to others, when there is any.

export default function Work() {
  const { t } = useWords()
  const router = useRouter()
  const { me } = useSession()
  const { current } = useSite()
  const projectId = current?.project.id ?? ''
  const siteId = current?.site.id
  const today = todayFor(me)
  const schedule = useQuery({ ...scheduleQuery(projectId), enabled: !!projectId })
  const tasks = useQuery({ ...myTasksQuery, enabled: !!me })
  const given = useQuery({ ...givenTasksQuery, enabled: !!me })
  const issues = useQuery({ ...openIssuesQuery(projectId, siteId ?? ''), enabled: !!siteId })
  const all = [schedule, tasks, given, issues]
  const week = weekPlan(schedule.data, siteId)
  const reload = () => void Promise.all(all.map((q) => q.refetch()))

  const part = (label: string, q: (typeof all)[number], count: number, none: string, rows: React.ReactNode) => (
    <View style={{ gap: space.sm }}>
      <SectionHead label={label} count={count || undefined} />
      {q.isLoading ? <Loading label={t.loading} /> : null}
      {q.isError ? <Notice text={q.error instanceof ApiError ? q.error.message : t.couldNotLoad} /> : null}
      {q.isSuccess && !count ? <Notice tone="info" text={none} /> : null}
      {count ? <Card>{rows}</Card> : null}
    </View>
  )

  return (
    <Screen>
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={all.some((q) => q.isRefetching)} onRefresh={reload} />}>
        <PageHero title={t.work.title} figure={week.length || null} figureLabel={t.work.weekWord} />
        <Button kind="accent" label={t.work.tellDone} icon={<Plus size={20} color={colors.onBrand} strokeWidth={2.4} />} onPress={() => router.push({ pathname: '/form/[kind]', params: { kind: 'work' } })} />
        <Button kind="secondary" label={t.give.title} icon={<ListTodo size={20} color={colors.ink} strokeWidth={2} />} onPress={() => router.push('/give-task')} />
        {part(t.work.thisWeek, schedule, week.length, schedule.data?.activities.length ? t.work.noPlan : t.work.noPlanAtAll, week.map((a, i) => <ActivityRow key={a.id} a={a} first={i === 0} />))}
        {schedule.data?.activities.length ? <Button small kind="text" label={t.plan.whole} onPress={() => router.push('/plan')} style={{ alignSelf: 'flex-start' }} /> : null}
        {part(t.work.tasks, tasks, tasks.data?.items.length ?? 0, t.work.noTasks, tasks.data?.items.map((x, i) => <TaskRow key={x.id} task={x} today={today} first={i === 0} />))}
        {given.data?.items.length ? part(t.work.given, given, given.data.items.length, '', given.data.items.map((x, i) => <TaskRow key={x.id} task={x} today={today} first={i === 0} given />)) : null}
        {part(t.work.openProblems, issues, issues.data?.length ?? 0, t.work.noProblems, issues.data?.map((x, i) => <ProblemRow key={x.id} issue={x} first={i === 0} />))}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 12, paddingBottom: 24, gap: space.lg },
})
