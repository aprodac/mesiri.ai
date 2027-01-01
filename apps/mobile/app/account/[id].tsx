import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronUp } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { num, rupees } from '../../src/lib/approvals'
import { accountMoves, MOVES_PAGE, moneyQueries, seesMoney, undoMove, undoReceipt, undoSupplierPayment, type MoneyMove } from '../../src/lib/money'
import { useSession } from '../../src/lib/session'
import { AskFirst } from '../../src/components/TakeBack'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Card, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-53: one account's lines in and out, the last 50 first and older on a tap (MOB-60): where a site's cash went. Tap a
// line: owner, admin and accounts take back a move (MOB-55), a client's money or a supplier's payment (MOB-56); an
// expense's payment opens the expense, where it is taken back.

export default function AccountPage() {
  const { t } = useWords()
  const m = t.money
  const { id } = useLocalSearchParams<{ id: string }>()
  const { me } = useSession()
  const user = me?.user_id ?? ''
  const client = useQueryClient()
  const accounts = useQuery({ ...moneyQueries(user).accounts, enabled: !!me })
  const [shown, setShown] = React.useState(MOVES_PAGE)
  const moves = useQuery({ ...accountMoves(user, id, shown), enabled: !!me && !!id, placeholderData: keepPreviousData })
  const list = accounts.data ?? []
  const account = list.find((a) => a.id === id)
  const day = useShortDate()
  const router = useRouter()
  const [open, setOpen] = React.useState<string | null>(null)
  // A move is undone by its own id; the rest by the receipt or payment the line came from.
  const undone = new Set((moves.data ?? []).filter((x) => x.transaction_type === 'reversal').map((x) => x.source_id))
  const isUndone = (x: MoneyMove) => x.transaction_type !== 'reversal' && undone.has(x.transaction_type === 'transfer' ? x.id : x.source_id)
  const undoOf = (x: MoneyMove): { ask: string; run: () => Promise<unknown> } | null => {
    if (!seesMoney(me?.role) || isUndone(x)) return null
    if (x.transaction_type === 'transfer') return { ask: m.undoMoveAsk(rupees(x.amount)), run: () => undoMove(x.id) }
    if (x.transaction_type === 'fund_received' && x.source_type === 'client_receipt' && x.source_id) return { ask: m.undoReceivedAsk(rupees(x.amount)), run: () => undoReceipt(x.source_id as string) }
    if (x.transaction_type === 'expense_payment' && x.source_type === 'expense_payment' && !x.expense_id && x.vendor_id && x.source_id)
      return { ask: m.undoSupplierAsk(rupees(x.amount), x.vendor_name ?? ''), run: () => undoSupplierPayment(x.vendor_id as string, x.source_id as string) }
    return null
  }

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
              const under = [...new Set([kind, other, x.vendor_name, day(x.occurred_date), isUndone(x) ? m.moves.reversal : null])].filter((w) => w && w !== said)
              const undo = undoOf(x)
              const more = !!undo || !!x.expense_id
              const sum = `${into ? '+' : '−'} ${rupees(String(Math.abs(num(x.amount))))}`
              return (
                <View key={x.id} style={i > 0 && styles.line}>
                <Pressable disabled={!more} accessible accessibilityRole={more ? 'button' : undefined} accessibilityState={more ? { expanded: open === x.id } : undefined} accessibilityLabel={`${said}, ${sum}, ${under.join(', ')}`} onPress={() => setOpen(open === x.id ? null : x.id)} style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.sand }]}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.strong}>{said}</Text>
                    <Text style={font.small}>{under.join(' · ')}</Text>
                  </View>
                  <Text style={[font.figure, into && { color: colors.done }]}>{sum}</Text>
                  {more ? open === x.id ? <ChevronUp size={18} color={colors.muted} /> : <ChevronDown size={18} color={colors.muted} /> : <View style={{ width: 18 }} />}
                </Pressable>
                {open === x.id && (undo || x.expense_id) ? (
                  <View style={styles.undo}>
                    {x.expense_id ? <Button small kind="text" label={m.seeExpense} onPress={() => router.push({ pathname: '/spent/[id]', params: { id: x.expense_id as string } })} style={{ alignSelf: 'flex-start' }} /> : null}
                    {undo ? <AskFirst label={m.undo} ask={undo.ask} yes={m.undoYes} run={async () => { await undo.run(); setOpen(null); await Promise.all(['money', 'office'].map((k) => client.invalidateQueries({ queryKey: [k] }))) }} /> : null}
                  </View>
                ) : null}
                </View>
              )
            })}
          </Card>
        ) : null}
        {moves.isSuccess && moves.data.length >= (moves.isPlaceholderData ? 1 : shown) ? <Button kind="secondary" label={m.older} busy={moves.isPlaceholderData} disabled={moves.isPlaceholderData} onPress={() => setShown(shown + MOVES_PAGE)} /> : null}
        {moves.isSuccess && !moves.data.length ? <Notice tone="info" text={m.noMoves} /> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10 },
  undo: { paddingHorizontal: 14, paddingBottom: 6 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
