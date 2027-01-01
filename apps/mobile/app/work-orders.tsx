import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { useSession, useSite } from '../src/lib/session'
import { workOrdersQuery } from '../src/lib/work-orders'
import { Progress, useShortDate } from '../src/components/WorkRows'
import { BackHeader, Card, CategoryTile, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-67: the work given to subcontractors at this site, and how far each is.

export default function WorkOrders() {
  const { t } = useWords()
  const s = t.subs
  const router = useRouter()
  const { me } = useSession()
  const { current } = useSite()
  const day = useShortDate()
  const list = useQuery({ ...workOrdersQuery(current?.project.id ?? '', current?.site.id ?? ''), enabled: !!me && !!current })
  return (
    <Screen>
      <BackHeader cat="work" title={s.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void list.refetch()} />}>
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {list.isError ? <Notice text={list.error instanceof ApiError ? list.error.message : t.couldNotLoad} /> : null}
        {list.isSuccess && !list.data.length ? <Notice tone="info" text={s.none} /> : null}
        {list.data?.length ? (
          <Card>
            {list.data.map((w, i) => {
              const pct = Number(w.totals.progress_pct)
              const under = [w.status === 'completed' ? s.finished : t.work.percent(pct), w.site_id ? null : s.wholeProject, w.end_date && w.status !== 'completed' ? t.work.until(day(w.end_date)) : null].filter(Boolean).join(' · ')
              const what = w.title ?? w.lines.map((x) => x.description).join(', ')
              const check = w.lines.some((x) => Number(x.proposed) > 0)
              return (
                <Pressable key={w.id} accessibilityRole="button" accessibilityLabel={`${w.vendor_name}. ${what}. ${under}${check ? `. ${s.toCheck}` : ''}`} onPress={() => router.push({ pathname: '/work-order/[id]', params: { id: w.id } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                  <CategoryTile cat="work" size={36} />
                  <View style={{ flex: 1, gap: 4 }}>
                    <Text style={font.strong}>{w.vendor_name}</Text>
                    <Text style={font.small} numberOfLines={2}>{what}</Text>
                    <Progress value={pct} warn={w.lines.some((x) => x.over_agreed)} />
                    <Text style={font.tiny}>{under}</Text>
                    {check ? <Text style={[font.small, { color: colors.warn }]}>{s.toCheck}</Text> : null}
                  </View>
                </Pressable>
              )
            })}
          </Card>
        ) : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: space.md, padding: 14 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
