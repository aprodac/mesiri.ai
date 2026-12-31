import * as React from 'react'
import { Image, KeyboardAvoidingView, Linking, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { newKey } from '../../src/lib/mesiri'
import { num, rupees } from '../../src/lib/approvals'
import { expenseQueries, moneyQueries, payExpense, seesMoney, spendAdvance, stillOwed, undoExpense, undoExpensePayment } from '../../src/lib/money'
import { todayFor, useSession } from '../../src/lib/session'
import { digits, Field, Input, SaveBar } from '../../src/components/FormBits'
import { AskFirst } from '../../src/components/TakeBack'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Card, Chip, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-54: one expense with its bill and what was paid on it. Owner, admin and accounts pay it here, or pay back the
// person who paid (POST /expenses/{id}/payments). Live, never queued. MOB-55: they take a payment or the
// whole expense back here too, and use the supplier's advance on it.

const isPdf = (url: string) => /\.pdf($|\?)/i.test(url)

export default function SpentPage() {
  const { t } = useWords()
  const m = t.money
  const { id } = useLocalSearchParams<{ id: string }>()
  const { me } = useSession()
  const client = useQueryClient()
  const router = useRouter()
  const day = useShortDate()
  const user = me?.user_id ?? ''
  const q = expenseQueries(user)
  const on = !!me && !!id
  const one = useQuery({ ...q.one(id), enabled: on })
  const paid = useQuery({ ...q.payments(id), enabled: on })
  const photos = useQuery({ ...q.photos(id), enabled: on })
  const mayPay = seesMoney(me?.role)
  const accounts = useQuery({ ...moneyQueries(user).accounts, enabled: on && mayPay })
  const list = (accounts.data ?? []).filter((a) => a.status.toLowerCase() === 'active')
  const x = one.data
  const back = x?.payment_status.toLowerCase() === 'reimbursable'
  const left = paid.data?.left ?? '0'
  const [typed, setTyped] = React.useState<string | null>(null)
  const amount = typed ?? (num(left) > 0 ? String(num(left)) : '')
  const [account, setAccount] = React.useState<string | null>(null)
  const [method, setMethod] = React.useState<string | null>(null)
  const [reference, setReference] = React.useState('')
  const [when, setWhen] = React.useState<'today' | 'yesterday'>('today')
  const [sent, setSent] = React.useState(false)
  const paying = mayPay && !!x && (sent || (paid.isSuccess && stillOwed(x) && num(left) > 0))
  const today = todayFor(me)
  const before = new Date(`${today}T12:00:00Z`)
  before.setUTCDate(before.getUTCDate() - 1)

  // One key per entry as it reads: a second try of the same entry never pays twice.
  const entry = JSON.stringify([amount, account, method, reference, when])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) key.current = { entry, key: newKey() }

  const again = async () => {
    setTyped(null)
    await Promise.all(['money', 'office'].map((k) => client.invalidateQueries({ queryKey: [k] })))
  }
  const save = async () => {
    await payExpense(key.current.key, id, { account_id: account as string, amount, paid_date: when === 'today' ? today : before.toISOString().slice(0, 10), method, reference: reference.trim() || null })
    setSent(true)
    for (const k of ['money', 'office']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () => (!(num(amount) > 0) ? t.expense.sayAmount : !sent && num(amount) > num(left) ? m.onlyLeft(rupees(left)) : !account ? m.sayFrom : null)
  const facts = x ? [x.vendor_name, x.category_name, [x.project_name, x.site_name].filter(Boolean).join(' · '), day(x.occurred_date), x.created_by_name ? m.toldBy(x.created_by_name) : null].filter(Boolean) : []

  return (
    <Screen>
      <BackHeader cat="money" title={t.expense.title} subtitle={x?.expense_number ?? undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {one.isLoading ? <Loading label={t.loading} /> : null}
          {one.isError || paid.isError ? <Notice text={t.couldNotLoad} /> : null}
          {x ? (
            <View style={{ gap: 4 }}>
              <Text style={font.title}>{rupees(x.amount)}</Text>
              {x.description ? <Text style={font.strong}>{x.description}</Text> : null}
              {facts.map((f) => (
                <Text key={f} style={font.small}>{f}</Text>
              ))}
              {!stillOwed(x) ? <Text style={[font.strong, { color: colors.done }]}>{m.paidWord}</Text> : null}
              {back && x.created_by_name ? <Text style={[font.strong, { color: colors.warn }]}>{m.ownPocket(x.created_by_name)}</Text> : null}
              {stillOwed(x) && paid.data ? <Text style={[font.strong, { color: colors.warn }]}>{m.leftToPay(rupees(left))}</Text> : null}
            </View>
          ) : null}
          {photos.data?.map((p) =>
            isPdf(p.url) ? (
              <Button key={p.id} kind="secondary" label={m.openBill} onPress={() => void Linking.openURL(p.url)} />
            ) : (
              <Image key={p.id} source={{ uri: p.url }} accessibilityLabel={t.expense.photo} style={styles.photo} resizeMode="contain" />
            ),
          )}
          {photos.isSuccess && !photos.data.length ? <Text style={font.small}>{m.noBill}</Text> : null}
          {paid.data?.payments.length ? (
            <Card>
              {paid.data.payments.map((p, i) => (
                <View key={p.id} style={[styles.pay, i > 0 && styles.line]}>
                  <View style={styles.row}>
                  <Text style={[font.body, { flex: 1 }]}>{[p.from_advance ? m.fromAdvance : p.account_name, day(p.paid_date), p.status === 'confirmed' ? null : m.moves.reversal].filter(Boolean).join(' · ')}</Text>
                  <Text style={[font.figure, p.status !== 'confirmed' && { textDecorationLine: 'line-through' }]}>{rupees(p.amount)}</Text>
                  </View>
                  {mayPay && !sent && p.status === 'confirmed' ? <AskFirst label={m.undo} ask={p.from_advance ? m.undoAdvanceAsk : m.undoPaidAsk(rupees(p.amount), p.account_name)} yes={m.undoYes} run={async () => { await undoExpensePayment(id, p.id); await again() }} /> : null}
                </View>
              ))}
            </Card>
          ) : null}
          {paying ? (
            <>
              {paid.data?.vendor_advance ? (
                <View style={{ gap: space.sm }}>
                  <Notice tone="info" text={m.holdsAdvance(paid.data.vendor_advance.vendor, rupees(paid.data.vendor_advance.left))} />
                  <AskFirst label={m.useAdvance} ask={m.useAdvanceAsk} yes={m.useAdvanceYes} run={async () => { await spendAdvance(id, paid.data.vendor_advance as NonNullable<typeof paid.data.vendor_advance>); await again() }} />
                </View>
              ) : null}
              <Field label={t.expense.amount} right={<Text style={font.small}>{m.leftOn(rupees(left))}</Text>}>
                <Input accessibilityLabel={t.expense.amount} keyboardType="decimal-pad" value={amount} onChangeText={(v) => setTyped(digits(v))} placeholder="₹" style={{ fontSize: 28 }} />
              </Field>
              <Field label={m.from}>
                <View style={styles.wrap}>
                  {list.map((a) => (
                    <Chip key={a.id} label={a.name} selected={account === a.id} onPress={() => setAccount(a.id)} />
                  ))}
                </View>
                {accounts.isSuccess && !list.length ? <Notice text={m.noAccounts} /> : null}
                {accounts.isError ? <Notice text={t.couldNotLoad} /> : null}
              </Field>
              <Field label={m.when}>
                <View style={styles.wrap}>
                  <Chip label={t.today} selected={when === 'today'} onPress={() => setWhen('today')} />
                  <Chip label={m.yesterday} selected={when === 'yesterday'} onPress={() => setWhen('yesterday')} />
                </View>
              </Field>
              <Field label={m.how}>
                <View style={styles.wrap}>
                  {(['bank_transfer', 'upi', 'cheque', 'cash'] as const).map((w) => (
                    <Chip key={w} label={m.methods[w]} selected={method === w} onPress={() => setMethod(method === w ? null : w)} />
                  ))}
                </View>
              </Field>
              <Field label={m.reference}>
                <Input accessibilityLabel={m.reference} value={reference} onChangeText={setReference} maxLength={80} />
              </Field>
            </>
          ) : null}
          {x && mayPay && !sent ? <AskFirst label={m.undoExpense} ask={m.undoExpenseAsk} yes={m.undoYes} run={async () => { await undoExpense(id); if (router.canGoBack()) router.back(); else router.replace('/money'); await again() }} /> : null}
        </ScrollView>
        {paying ? <SaveBar label={back ? m.payBack : m.markPaid} save={save} check={check} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  pay: { paddingHorizontal: 14, paddingVertical: 6 },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  photo: { width: '100%', height: 320, borderRadius: 14, backgroundColor: colors.sand },
})
