import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { num, rupees } from '../src/lib/approvals'
import { newKey } from '../src/lib/mesiri'
import { moneyQueries, moveMoney } from '../src/lib/money'
import { todayFor, useSession } from '../src/lib/session'
import { digits, Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { space, font } from '../src/theme'

// MOB-53: money from one of the company's accounts to another: a site's cash topped up from the bank, or cash put in
// the bank (POST /finance/transfers, the dashboard's own). Live, never queued. Never more than the account holds, as there.

export default function MoneyMovePage() {
  const { t } = useWords()
  const m = t.money
  const { me } = useSession()
  const client = useQueryClient()
  const accounts = useQuery({ ...moneyQueries(me?.user_id ?? '').accounts, enabled: !!me })
  const list = (accounts.data ?? []).filter((a) => a.status.toLowerCase() === 'active')
  const [from, setFrom] = React.useState<string | null>(null)
  const [to, setTo] = React.useState<string | null>(null)
  const [amount, setAmount] = React.useState('')
  const [when, setWhen] = React.useState<'today' | 'yesterday'>('today')
  const [note, setNote] = React.useState('')
  const source = list.find((a) => a.id === from)
  const today = todayFor(me)
  const before = new Date(`${today}T12:00:00Z`)
  before.setUTCDate(before.getUTCDate() - 1)

  // One key per entry as it reads: a second try of the same entry never moves the money twice.
  const entry = JSON.stringify([from, to, amount, when, note])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) key.current = { entry, key: newKey() }

  const save = async () => {
    await moveMoney(key.current.key, {
      from_account_id: from as string,
      to_account_id: to as string,
      amount,
      occurred_date: when === 'today' ? today : before.toISOString().slice(0, 10),
      description: note.trim() || null,
    })
    for (const k of ['money', 'office']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () =>
    !source ? m.sayMoveFrom : !to ? m.sayMoveTo : !(num(amount) > 0) ? t.expense.sayAmount : num(amount) > num(source.current_balance) ? m.notEnough(rupees(source.current_balance)) : null

  return (
    <Screen>
      <BackHeader cat="money" title={m.move} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {accounts.isLoading ? <Loading label={t.loading} /> : null}
          {accounts.isError ? <Notice text={t.couldNotLoad} /> : null}
          <Field label={m.from} right={source ? <Text style={font.small}>{m.inIt(rupees(source.current_balance))}</Text> : undefined}>
            <View style={styles.wrap}>
              {list.map((a) => (
                <Chip
                  key={a.id}
                  label={a.name}
                  selected={from === a.id}
                  onPress={() => {
                    setFrom(a.id)
                    if (to === a.id) setTo(null)
                  }}
                />
              ))}
            </View>
          </Field>
          {source ? (
            <Field label={m.toWhich}>
              <View style={styles.wrap}>
                {list
                  .filter((a) => a.id !== from)
                  .map((a) => (
                    <Chip key={a.id} label={a.name} selected={to === a.id} onPress={() => setTo(a.id)} />
                  ))}
              </View>
            </Field>
          ) : null}
          <Field label={t.expense.amount}>
            <Input accessibilityLabel={t.expense.amount} keyboardType="decimal-pad" value={amount} onChangeText={(v) => setAmount(digits(v))} placeholder="₹" style={{ fontSize: 28 }} />
          </Field>
          <Field label={m.when}>
            <View style={styles.wrap}>
              <Chip label={t.today} selected={when === 'today'} onPress={() => setWhen('today')} />
              <Chip label={m.yesterday} selected={when === 'yesterday'} onPress={() => setWhen('yesterday')} />
            </View>
          </Field>
          <Field label={t.note}>
            <Input accessibilityLabel={t.note} value={note} onChangeText={setNote} maxLength={200} />
          </Field>
        </ScrollView>
        <SaveBar save={save} check={check} />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
