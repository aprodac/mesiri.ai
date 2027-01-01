import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { rupees } from '../../src/lib/approvals'
import { billsQuery, makeBill } from '../../src/lib/bills'
import { useSession, useSite } from '../../src/lib/session'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Card, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-69: this project's bills to the client, newest first, and a new one from the work measured and not billed yet.
// While one is still being made there is no second: the server allows one draft a project.

export default function Bills() {
  const { t } = useWords()
  const b = t.bills
  const router = useRouter()
  const client = useQueryClient()
  const day = useShortDate()
  const { me } = useSession()
  const { current } = useSite()
  const project = current?.project.id ?? ''
  const list = useQuery({ ...billsQuery(project), enabled: !!me && !!current })
  const rows = list.data ?? []
  const make = useMutation({
    mutationFn: () => makeBill(project),
    retry: false,
    networkMode: 'always',
    onSuccess: (made) => router.push({ pathname: '/bill/[id]', params: { id: made.id } }),
    // Also after a refusal or a lost answer: the draft may be there.
    onSettled: () => {
      for (const k of ['bills', 'approvals', 'money', 'office']) void client.invalidateQueries({ queryKey: [k] })
    },
  })
  return (
    <Screen>
      <BackHeader cat="money" title={b.title} subtitle={current?.project.name} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void list.refetch()} />}>
        {list.isSuccess && !rows.some((x) => x.status === 'draft') ? (
          <View style={{ gap: space.sm }}>
            <Button kind="accent" label={b.make} icon={<Plus size={20} color={colors.onBrand} strokeWidth={2.4} />} busy={make.isPending} disabled={make.isPending} onPress={() => make.mutate()} />
            <Text style={font.small}>{b.makeNote}</Text>
          </View>
        ) : null}
        {make.isError ? <Notice text={make.error instanceof ApiError ? make.error.message : t.couldNotLoad} /> : null}
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {list.isError ? <Notice text={list.error instanceof ApiError ? list.error.message : t.couldNotLoad} /> : null}
        {list.isSuccess && !rows.length ? <Notice tone="info" text={b.none} /> : null}
        {rows.length ? (
          <Card>
            {rows.map((x, i) => {
              const under = [b.states[x.status], day(x.bill_date)].filter(Boolean).join(' · ')
              return (
                <Pressable key={x.id} accessibilityRole="button" accessibilityLabel={`${x.ref}, ${rupees(x.net)}. ${under}`} onPress={() => router.push({ pathname: '/bill/[id]', params: { id: x.id } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.strong}>{x.ref}</Text>
                    <Text style={[font.small, x.status === 'draft' && { color: colors.warn }]}>{under}</Text>
                  </View>
                  <Text style={[font.figure, x.status === 'certified' && { color: colors.done }, x.status === 'cancelled' && { color: colors.muted }]}>{rupees(x.net)}</Text>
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
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 64, paddingHorizontal: 14, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
