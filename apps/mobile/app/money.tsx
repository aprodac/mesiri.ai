import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { num, rupees } from '../src/lib/approvals'
import { expenseQueries, moneyQueries, seesMoney, stillOwed } from '../src/lib/money'
import { todayFor, useSession } from '../src/lib/session'
import { useShortDate } from '../src/components/WorkRows'
import { BackHeader, Button, Card, Chip, Label, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-30: who owes us and whom we owe. A client's bill opens "Money received", a supplier "Pay a supplier" (MOB-31).
// MOB-54: what was spent, the last three months first and older on a tap, and all that is not paid yet, however old
// (MOB-60); one opens with its bill.
// MOB-52: the cash and bank accounts with what is in them, and adding one.

export default function MoneyPage() {
  const { t } = useWords()
  const m = t.money
  const router = useRouter()
  const { me } = useSession()
  // A project manager sees the accounts and tops up a site's cash (MOB-53); what clients and suppliers owe is not theirs.
  const all = seesMoney(me?.role)
  const [picked, setSide] = React.useState<'collect' | 'pay' | 'spent' | 'accounts'>(all ? 'collect' : 'accounts')
  const side = all || picked === 'spent' ? picked : 'accounts'
  const [unpaid, setUnpaid] = React.useState(false)
  const day = useShortDate()
  const from = new Date(`${todayFor(me)}T12:00:00Z`)
  const [months, setMonths] = React.useState(3)
  from.setUTCDate(from.getUTCDate() - months * 30)
  const q = moneyQueries(me?.user_id ?? '')
  const collect = useQuery({ ...q.collect, enabled: !!me && all })
  const pay = useQuery({ ...q.pay, enabled: !!me && all })
  const accounts = useQuery({ ...q.accounts, enabled: !!me })
  const x = expenseQueries(me?.user_id ?? '')
  const recent = useQuery({ ...x.list(from.toISOString().slice(0, 10), months === 3), enabled: !!me && side === 'spent' && !unpaid, placeholderData: keepPreviousData })
  const owed = useQuery({ ...x.unpaid, enabled: !!me && side === 'spent' && unpaid })
  const spent = unpaid ? owed : recent
  const expenses = (spent.data ?? []).filter((e) => !unpaid || stillOwed(e))
  const now = side === 'spent' ? spent : side === 'collect' ? collect : side === 'pay' ? pay : accounts
  const mine = (accounts.data ?? []).filter((a) => a.status.toLowerCase() === 'active')
  const total = side === 'spent' ? (unpaid && owed.data ? String(expenses.reduce((sum, e) => sum + num(e.amount) - num(e.paid_amount), 0)) : undefined) : side === 'collect' ? collect.data?.outstanding : side === 'pay' ? pay.data?.totals.payable : accounts.data ? String(mine.reduce((sum, a) => sum + num(a.current_balance), 0)) : undefined
  const clients = (collect.data?.clients ?? []).filter((c) => num(c.outstanding) > 0 || num(c.unapplied) > 0)
  const vendors = (pay.data?.vendors ?? []).filter((v) => num(v.balance) !== 0)

  return (
    <Screen>
      <BackHeader cat="money" title={m.title} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={now.isRefetching} onRefresh={() => void now.refetch()} />}>
        <View style={styles.wrap}>
          {all ? <Chip label={m.collect} selected={side === 'collect'} onPress={() => setSide('collect')} /> : null}
          {all ? <Chip label={m.pay} selected={side === 'pay'} onPress={() => setSide('pay')} /> : null}
          <Chip label={m.spent} selected={side === 'spent'} onPress={() => setSide('spent')} />
          <Chip label={m.accounts} selected={side === 'accounts'} onPress={() => setSide('accounts')} />
        </View>
        {now.isLoading ? <Loading label={t.loading} /> : null}
        {now.isError ? <Notice text={t.couldNotLoad} /> : null}
        {total != null ? (
          <View>
            <Label>{side === 'collect' ? m.collectTotal : side === 'pay' ? m.payTotal : side === 'spent' ? t.expense.notPaid : m.accountsTotal}</Label>
            <Text style={font.title}>{rupees(total)}</Text>
          </View>
        ) : null}

        {side === 'collect'
          ? clients.map((c) => (
              <Card key={c.client_id ?? c.client}>
                <View style={styles.row}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.strong}>{c.client}</Text>
                    {num(c.unapplied) ? <Text style={font.small}>{m.onAccount(rupees(c.unapplied))}</Text> : null}
                  </View>
                  <Text style={font.bigFigure}>{rupees(c.outstanding)}</Text>
                </View>
                {c.open_bills.map((b) => (
                  <Pressable key={b.id} accessibilityRole="button" accessibilityLabel={`${b.ref}: ${m.received}`} onPress={() => router.push({ pathname: '/receipt', params: { bill: b.id } })} style={({ pressed }) => [styles.row, styles.line, pressed && { backgroundColor: colors.sand }]}>
                    <View style={{ flex: 1, gap: 2 }}>
                      <Text style={font.body}>{[b.ref, b.project].filter(Boolean).join(' · ')}</Text>
                      <Text style={[font.small, b.days > 30 && { color: colors.warn }]}>{m.daysOld(b.days)}</Text>
                    </View>
                    <Text style={font.figure}>{rupees(b.left)}</Text>
                    <ChevronRight size={18} color={colors.muted} />
                  </Pressable>
                ))}
              </Card>
            ))
          : null}
        {side === 'collect' && collect.isSuccess && !clients.length ? <Notice tone="info" text={m.nobodyOwes} /> : null}

        {side === 'pay' && vendors.length ? (
          <Card>
            {vendors.map((v, i) => (
              <Pressable key={v.id} accessibilityRole="button" accessibilityLabel={`${v.name}: ${m.paySupplier}`} onPress={() => router.push({ pathname: '/receipt', params: { vendor: v.id } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={font.strong}>{v.name}</Text>
                  {num(v.overdue) ? <Text style={[font.small, { color: colors.warn }]}>{t.office.overdue(rupees(v.overdue))}</Text> : null}
                  {num(v.unbilled) ? <Text style={font.small}>{t.office.unbilled(rupees(v.unbilled))}</Text> : null}
                  {num(v.balance) < 0 ? <Text style={font.small}>{m.paidAhead}</Text> : null}
                </View>
                <Text style={font.bigFigure}>{rupees(v.balance)}</Text>
                <ChevronRight size={18} color={colors.muted} />
              </Pressable>
            ))}
          </Card>
        ) : null}
        {side === 'pay' && pay.isSuccess && !vendors.length ? <Notice tone="info" text={m.oweNobody} /> : null}

        {side === 'spent' && spent.isSuccess ? (
          <View style={styles.wrap}>
            <Chip label={m.lastMonths(months)} selected={!unpaid} onPress={() => setUnpaid(false)} />
            <Chip label={t.expense.notPaid} selected={unpaid} onPress={() => setUnpaid(true)} />
          </View>
        ) : null}
        {side === 'spent' && expenses.length ? (
          <Card>
            {expenses.map((e, i) => {
              const what = e.description || e.vendor_name || e.category_name || t.expense.title
              return (
                <Pressable key={e.id} accessibilityRole="button" accessibilityLabel={`${what}: ${rupees(e.amount)}`} onPress={() => router.push({ pathname: '/spent/[id]', params: { id: e.id } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.strong} numberOfLines={2}>{what}</Text>
                    <Text style={font.small}>{[day(e.occurred_date), e.vendor_name === what ? null : e.vendor_name, e.project_name].filter(Boolean).join(' · ')}</Text>
                    {stillOwed(e) ? <Text style={[font.small, { color: colors.warn }]}>{e.payment_status.toLowerCase() === 'reimbursable' && e.created_by_name ? m.ownPocket(e.created_by_name) : num(e.paid_amount) > 0 ? m.leftToPay(rupees(String(num(e.amount) - num(e.paid_amount)))) : t.expense.notPaid}</Text> : null}
                  </View>
                  <Text style={font.figure}>{rupees(e.amount)}</Text>
                  <ChevronRight size={18} color={colors.muted} />
                </Pressable>
              )
            })}
          </Card>
        ) : null}
        {side === 'spent' && spent.isSuccess && !expenses.length ? <Notice tone="info" text={unpaid ? m.allPaid : m.nothingSpent(months)} /> : null}
        {side === 'spent' && !unpaid && recent.isSuccess ? <Button kind="secondary" label={m.older} busy={recent.isPlaceholderData} disabled={recent.isPlaceholderData} onPress={() => setMonths(months + 3)} /> : null}

        {side === 'accounts' && mine.length ? (
          <Card>
            {mine.map((a, i) => (
              <Pressable key={a.id} accessibilityRole="button" accessibilityLabel={`${a.name}: ${rupees(a.current_balance)}`} onPress={() => router.push({ pathname: '/account/[id]', params: { id: a.id } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                <Text style={[font.strong, { flex: 1 }]}>{a.name}</Text>
                <Text style={[font.bigFigure, num(a.current_balance) < 0 && { color: colors.danger }]}>{rupees(a.current_balance)}</Text>
                <ChevronRight size={18} color={colors.muted} />
              </Pressable>
            ))}
          </Card>
        ) : null}
        {side === 'accounts' && accounts.isSuccess && !mine.length ? <Notice tone="info" text={m.noAccounts} /> : null}
        {side === 'accounts' && mine.length > 1 ? <Button kind="accent" label={m.move} onPress={() => router.push('/money-move')} /> : null}
        {side === 'accounts' && all ? <Button kind={mine.length > 1 ? 'secondary' : 'accent'} label={m.addAccount} onPress={() => router.push('/account-new')} /> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
