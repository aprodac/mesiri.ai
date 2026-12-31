import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { newKey } from '../src/lib/mesiri'
import { num, rupees } from '../src/lib/approvals'
import { moneyQueries, paySupplier, recordReceipt } from '../src/lib/money'
import { todayFor, useSession } from '../src/lib/session'
import { digits, Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Button, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-30: money a client paid on one bill (?bill=) or on account of its project (MOB-50), or paid to a supplier (?vendor=, MOB-31). Sent live: with no signal it says so and
// keeps what was typed. The same key goes with a second try, so a lost answer never records it twice.

export default function ReceiptPage() {
  const { t } = useWords()
  const m = t.money
  const { bill: id, vendor } = useLocalSearchParams<{ bill?: string; vendor?: string }>()
  const { me } = useSession()
  const client = useQueryClient()
  const router = useRouter()
  const q = moneyQueries(me?.user_id ?? '')
  const collect = useQuery({ ...q.collect, enabled: !!me && !vendor })
  const pay = useQuery({ ...q.pay, enabled: !!me && !!vendor })
  const source = vendor ? pay : collect
  const accounts = useQuery({ ...q.accounts, enabled: !!me })
  const owner = collect.data?.clients.find((c) => c.open_bills.some((b) => b.id === id))
  const open = owner?.open_bills.find((b) => b.id === id)
  const supplier = pay.data?.vendors.find((v) => v.id === vendor)
  const found = supplier ? { left: String(Math.max(0, num(supplier.balance))), names: [supplier.name], project: null } : open ? { left: open.left, names: [open.ref, owner?.client, open.project], project: open.project_id } : undefined
  // Held while the page is open: once paid in full the bill leaves the list.
  const [bill, setBill] = React.useState(found)
  const [amount, setAmount] = React.useState('')
  const [account, setAccount] = React.useState<string | null>(null)
  const [method, setMethod] = React.useState<string | null>(null)
  const [reference, setReference] = React.useState('')
  const [onAccount, setOnAccount] = React.useState(false)
  const [when, setWhen] = React.useState<'today' | 'yesterday'>('today')
  React.useEffect(() => {
    if (found && !bill) setBill(found)
  }, [found, bill])
  const today = todayFor(me)
  const before = new Date(`${today}T12:00:00Z`)
  before.setUTCDate(before.getUTCDate() - 1)
  const list = (accounts.data ?? []).filter((a) => a.status.toLowerCase() === 'active')

  // One key per entry as it reads: a changed entry is a new one, the same entry sent again is not.
  const entry = [amount, account, method, reference, when, onAccount].join('|')
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) key.current = { entry, key: newKey() }

  const save = async () => {
    const day = when === 'today' ? today : before.toISOString().slice(0, 10)
    const body = { amount, account_id: account as string, method, reference: reference.trim() || null }
    if (vendor) await paySupplier(key.current.key, vendor, { ...body, paid_date: day })
    else await recordReceipt(key.current.key, { ...body, ...(onAccount ? { kind: 'on_account', project_id: bill?.project as string } : { kind: 'bill', ra_bill_id: id as string }), received_on: day })
    for (const k of ['money', 'office']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () => (!(num(amount) > 0) ? t.expense.sayAmount : !vendor && !onAccount && num(amount) > num(bill?.left) ? m.tooMuch(rupees(bill?.left)) : !account ? (vendor ? m.sayFrom : m.sayAccount) : null)

  return (
    <Screen>
      <BackHeader cat="money" title={vendor ? m.paySupplier : m.received} subtitle={bill ? bill.names.filter(Boolean).join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {source.isLoading ? <Loading label={t.loading} /> : null}
          {!source.isLoading && !bill ? <Notice tone="info" text={source.isError ? t.couldNotLoad : vendor ? m.oweNobody : m.paidAlready} /> : null}
          {bill ? (
            <>
              <Field label={t.expense.amount} right={<Text style={font.small}>{vendor ? m.youOwe(rupees(bill.left)) : m.leftOn(rupees(bill.left))}</Text>}>
                <Input accessibilityLabel={t.expense.amount} keyboardType="decimal-pad" value={amount} onChangeText={(v) => setAmount(digits(v))} placeholder="₹" style={{ fontSize: 28 }} />
                {num(bill.left) > 0 ? (
                  <View style={styles.wrap}>
                    <Chip label={m.all} selected={!!amount && num(amount) === num(bill.left)} onPress={() => setAmount(String(num(bill.left)))} />
                  </View>
                ) : null}
                {vendor && num(amount) > num(bill.left) ? <Text style={[font.small, { color: colors.warn }]}>{m.advance(rupees(num(amount) - num(bill.left)))}</Text> : null}
              </Field>
              {bill.project ? (
                <Field label={m.forWhat}>
                  <View style={styles.wrap}>
                    <Chip label={m.thisBill} selected={!onAccount} onPress={() => setOnAccount(false)} />
                    <Chip label={m.onAcc} selected={onAccount} onPress={() => setOnAccount(true)} />
                  </View>
                  {onAccount ? <Text style={font.small}>{m.onAccHow}</Text> : null}
                </Field>
              ) : null}
              <Field label={vendor ? m.from : m.into}>
                <View style={styles.wrap}>
                  {list.map((a) => (
                    <Chip key={a.id} label={a.name} selected={account === a.id} onPress={() => setAccount(a.id)} />
                  ))}
                </View>
                {accounts.isSuccess && !list.length ? (
                  <>
                    <Notice text={m.noAccounts} />
                    <Button small kind="secondary" label={m.addAccount} onPress={() => router.push('/account-new')} style={{ alignSelf: 'flex-start' }} />
                  </>
                ) : null}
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
                  {(['bank_transfer', 'upi', 'cheque', 'cash'] as const).map((x) => (
                    <Chip key={x} label={m.methods[x]} selected={method === x} onPress={() => setMethod(method === x ? null : x)} />
                  ))}
                </View>
              </Field>
              <Field label={m.reference}>
                <Input accessibilityLabel={m.reference} value={reference} onChangeText={setReference} maxLength={80} />
              </Field>
            </>
          ) : null}
        </ScrollView>
        {bill ? <SaveBar save={save} check={check} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl, backgroundColor: colors.ground },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
