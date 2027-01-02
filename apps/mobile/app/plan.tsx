import * as React from 'react'
import { RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { useSession, useSite } from '../src/lib/session'
import { scheduleQuery, wholePlan } from '../src/lib/work'
import { ActivityRow, Progress, useShortDate } from '../src/components/WorkRows'
import { BackHeader, Card, Label, Loading, Notice, Screen, SectionHead } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-70: the whole plan of the project (the dashboard's Schedule), not only this week: when it will finish at this pace,
// then every work, the late ones first. A tap opens the work.

export default function PlanPage() {
  const { t } = useWords()
  const p = t.plan
  const date = useShortDate()
  const { me } = useSession()
  const { current } = useSite()
  const plan = useQuery({ ...scheduleQuery(current?.project.id ?? ''), enabled: !!me && !!current })
  const s = plan.data?.summary
  const late = (s?.slip_days ?? 0) > 0
  const groups = wholePlan(plan.data)
  const empty = plan.isSuccess && !plan.data.activities.length
  return (
    <Screen>
      <BackHeader cat="work" title={p.title} subtitle={current?.project.name} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={plan.isRefetching} onRefresh={() => void plan.refetch()} />}>
        {plan.isLoading ? <Loading label={t.loading} /> : null}
        {plan.isError ? <Notice text={plan.error instanceof ApiError ? plan.error.message : t.couldNotLoad} /> : null}
        {empty ? <Notice tone="info" text={t.work.noPlanAtAll} /> : null}
        {s?.forecast_finish ? (
          <Card style={{ padding: space.lg, gap: space.sm }}>
            <Label>{p.finish}</Label>
            <Text style={font.title}>{date(s.forecast_finish)}</Text>
            <Text style={[font.body, late && { color: colors.warn }]}>{late ? `${t.work.lateBy(s.slip_days)}${s.planned_finish ? ` · ${p.planned(date(s.planned_finish))}` : ''}` : p.onTime}</Text>
            {s.contract_finish ? <Text style={font.small}>{p.promised(date(s.contract_finish))}</Text> : null}
            {s.progress !== null ? (
              <>
                <Progress value={s.progress} warn={late} />
                <Text style={font.tiny}>{t.work.percent(Math.round(s.progress))}</Text>
              </>
            ) : null}
          </Card>
        ) : null}
        {groups.map(([name, rows]) => (
          <View key={name} style={{ gap: space.sm }}>
            <SectionHead label={p.groups[name]} count={rows.length} />
            <Card>
              {rows.map((a, i) => (
                <ActivityRow key={a.id} a={a} first={i === 0} />
              ))}
            </Card>
          </View>
        ))}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg } })
