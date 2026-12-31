import { RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { num, rupees } from '../../src/lib/approvals'
import { accountMoves, moneyQueries } from '../../src/lib/money'
import { useSession } from '../../src/lib/session'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Card, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-53: one account's last 50 lines in and out: where a site's cash went. Read only; taking one back is on the dashboard.

export default function AccountPage() {
  const { t } = useWords()
  const m = t.money
  const { id } = useLocalSearchParams<{ id: string }>()
  const { me } = useSession()
  const user = me?.user_id ?? ''
  const accounts = useQuery({ ...moneyQueries(user).accounts, enabled: !!me })
  const moves = useQuery({ ...accountMoves(user, id), enabled: !!me && !!id })
  const list = accounts.data ?? []
  const account = list.find((a) => a.id === id)
  const day = useShortDate()

  return (
    <Screen>
      <BackHeader cat="money" title={account?.name ?? m.title} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={moves.isRefetching} onRefresh={() => void Promise.all([moves.refetch(), accounts.refetch()])} />}>
        {account ? (
          <View>
            <Label>{m.inItNow}</Label>
            <Text style={font.title}>{rupees(account.current_balance)}</Text>
          </View>
        ) : null}
        {moves.isLoading ? <Loading label={t.loading} /> : null}
        {moves.isError ? <Notice text={t.couldNotLoad} /> : null}
        {moves.data?.length ? (
          <Card>
            {moves.data.map((x, i) => {
              const into = x.to_account_id === id
              const other = list.find((a) => a.id === (into ? x.from_account_id : x.to_account_id))?.name
              const kind = m.moves[x.transaction_type]
              const said = x.description || x.vendor_name || other || kind || x.transaction_type.replace(/_/g, ' ')
              const under = [...new Set([kind, other, x.vendor_name, day(x.occurred_date)])].filter((w) => w && w !== said)
              const sum = `${into ? '+' : '−'} ${rupees(String(Math.abs(num(x.amount))))}`
              return (
                <View key={x.id} style={[styles.row, i > 0 && styles.line]} accessible accessibilityLabel={`${said}, ${sum}, ${under.join(', ')}`}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.strong}>{said}</Text>
                    <Text style={font.small}>{under.join(' · ')}</Text>
                  </View>
                  <Text style={[font.figure, into && { color: colors.done }]}>{sum}</Text>
                </View>
              )
            })}
          </Card>
        ) : null}
        {moves.isSuccess && !moves.data.length ? <Notice tone="info" text={m.noMoves} /> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
