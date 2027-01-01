import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { num, rupees } from '../../src/lib/approvals'
import { extrasQuery, isOpen } from '../../src/lib/extra'
import { useSession, useSite } from '../../src/lib/session'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Card, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-68: what the client asked for on this project beyond what was agreed: the undecided first.

export default function ExtraWork() {
  const { t } = useWords()
  const e = t.extra
  const router = useRouter()
  const day = useShortDate()
  const { me } = useSession()
  const { current } = useSite()
  const list = useQuery({ ...extrasQuery(current?.project.id ?? ''), enabled: !!me && !!current })
  const rows = [...(list.data?.items ?? [])].sort((a, b) => Number(isOpen(b)) - Number(isOpen(a)))
  const sums = ([[e.waiting, list.data?.summary.waiting], [e.approved, list.data?.summary.approved]] as const).filter(([, v]) => num(v))
  return (
    <Screen>
      <BackHeader cat="money" title={e.title} subtitle={current?.project.name} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void list.refetch()} />}>
        <Button kind="accent" label={e.add} icon={<Plus size={20} color={colors.onBrand} strokeWidth={2.4} />} onPress={() => router.push('/extra/new')} />
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {list.isError ? <Notice text={list.error instanceof ApiError ? list.error.message : t.couldNotLoad} /> : null}
        {list.isSuccess && !rows.length ? <Notice tone="info" text={`${e.none} ${e.note}`} /> : null}
        {sums.length ? (
          <Card style={{ padding: space.md, gap: space.sm }}>
            {sums.map(([name, v]) => (
              <View key={name} style={styles.two}>
                <Text style={font.body}>{name}</Text>
                <Text style={font.figure}>{rupees(v)}</Text>
              </View>
            ))}
          </Card>
        ) : null}
        {rows.length ? (
          <Card>
            {rows.map((x, i) => {
              const under = [x.ref, e.states[x.status], x.waiting_days !== null ? e.waited(x.waiting_days) : x.decided_on ? day(x.decided_on) : null].filter(Boolean).join(' · ')
              return (
                <Pressable key={x.id} accessibilityRole="button" accessibilityLabel={`${x.title}, ${rupees(x.amount)}. ${under}`} onPress={() => router.push({ pathname: '/extra/[id]', params: { id: x.id } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.strong}>{x.title}</Text>
                    <Text style={[font.small, x.status === 'draft' && { color: colors.warn }]}>{under}</Text>
                  </View>
                  <Text style={[font.figure, x.status === 'approved' && { color: colors.done }, (x.status === 'rejected' || x.status === 'cancelled') && { color: colors.muted }]}>{rupees(x.amount)}</Text>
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
  two: { flexDirection: 'row', justifyContent: 'space-between', gap: space.md },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 64, paddingHorizontal: 14, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
