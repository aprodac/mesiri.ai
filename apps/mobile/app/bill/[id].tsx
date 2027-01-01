import * as React from 'react'
import { KeyboardAvoidingView, Platform, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { num, rupees, submitClientBill } from '../../src/lib/approvals'
import { type Bill, billQuery, passBill, removeBill, setBillQuantity, withdrawBill } from '../../src/lib/bills'
import { moneyQueries } from '../../src/lib/money'
import { useSession } from '../../src/lib/session'
import { BillFacts } from '../../src/components/BillFacts'
import { Decision, type Choice } from '../../src/components/Decision'
import { digits, Field, Input } from '../../src/components/FormBits'
import { AskFirst } from '../../src/components/TakeBack'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Loading, Notice, Screen } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-69: one bill to the client. A draft's quantities can be put right, then it is marked sent and is closed for
// changes; after that, what the client passed, and the money when it comes (the receipt page, MOB-30). What they passed
// is only noted: the client still owes the whole bill (billing/receivables.py), so that stays the figure here.

const STALE = ['bills', 'approvals', 'approval', 'money', 'office']

export default function BillPage() {
  const { t } = useWords()
  const b = t.bills
  const { id } = useLocalSearchParams<{ id: string }>()
  const { me } = useSession()
  const router = useRouter()
  const client = useQueryClient()
  const day = useShortDate()
  const one = useQuery({ ...billQuery(id), enabled: !!me && !!id })
  const x = one.data
  const draft = x?.status === 'draft'
  const sent = x?.status === 'submitted' || x?.status === 'certified'
  const owed = useQuery({ ...moneyQueries(me?.user_id ?? '').collect, enabled: !!me && sent })
  const left = owed.data?.clients.flatMap((c) => c.open_bills).find((o) => o.id === id)?.left
  const fresh = () => {
    for (const k of STALE) void client.invalidateQueries({ queryKey: [k] })
  }
  const choices: Choice[] = draft && x.lines.some((l) => num(l.quantity) > 0) ? [{ id: 'submit', label: t.markSent, kind: 'accent', run: () => submitClientBill(id) }] : []
  return (
    <Screen>
      <BackHeader cat="money" title={x ? `${b.one} ${x.ref}` : b.title} subtitle={x ? [x.project_name, x.client_name].filter(Boolean).join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={one.isRefetching} onRefresh={() => void one.refetch()} />}>
          {one.isLoading ? <Loading label={t.loading} /> : null}
          {one.isError ? <Notice text={one.error instanceof ApiError ? (one.error.status === 404 ? b.gone : one.error.message) : t.couldNotLoad} /> : null}
          {x ? (
            <>
              <View style={{ gap: 2 }}>
                <Text style={font.title}>{rupees(x.net)}</Text>
                <Text style={font.body}>{x.certified_amount !== null && x.certified_on ? b.passedFor(rupees(x.certified_amount), day(x.certified_on)) : [b.states[x.status], day(x.bill_date)].filter(Boolean).join(' · ')}</Text>
                {left && num(left) !== num(x.net) ? <Text style={font.body}>{b.left(rupees(left))}</Text> : null}
              </View>
              {sent ? <Passed key={x.certified_amount ?? ''} bill={x} done={fresh} /> : null}
              {sent && num(left) > 0 ? <Button kind={x.status === 'certified' ? 'accent' : 'secondary'} label={t.money.received} onPress={() => router.push({ pathname: '/receipt', params: { bill: id } })} /> : null}
              {draft ? <Text style={font.small}>{b.tapToChange}</Text> : null}
              <BillFacts
                bill={x}
                onQuantity={
                  draft
                    ? async (line, quantity) => {
                        client.setQueryData(billQuery(id).queryKey, await setBillQuantity(id, line, quantity))
                        fresh()
                      }
                    : undefined
                }
              />
              {draft ? <Text style={font.small}>{t.sendItYourself}</Text> : null}
              {draft ? (
                <AskFirst
                  label={b.remove}
                  ask={b.removeAsk}
                  yes={b.removeYes}
                  run={async () => {
                    await removeBill(id)
                    if (router.canGoBack()) router.back()
                    else router.replace('/bill')
                    fresh()
                  }}
                />
              ) : null}
              {x.status === 'submitted' ? <AskFirst label={b.withdraw} ask={b.withdrawAsk} yes={b.withdrawYes} run={async () => (await withdrawBill(id), fresh())} /> : null}
            </>
          ) : null}
        </ScrollView>
        <Decision choices={choices} stale={STALE} back="/bill" />
      </KeyboardAvoidingView>
    </Screen>
  )
}

/** What the client's engineer passed, which may be less than the bill. Said again, the last one counts. */
function Passed({ bill, done }: { bill: Bill; done: () => void }) {
  const { t } = useWords()
  const b = t.bills
  const again = bill.status === 'certified'
  const [open, setOpen] = React.useState(false)
  const [amount, setAmount] = React.useState(String(num(bill.certified_amount ?? bill.net)))
  const go = useMutation({ mutationFn: () => passBill(bill.id, amount), retry: false, networkMode: 'always', onSuccess: () => (setOpen(false), done()) })
  const gap = num(bill.net) - num(bill.certified_amount)
  if (!open)
    return (
      <View style={{ gap: space.sm }}>
        {again && gap ? <Notice text={gap > 0 ? b.less(rupees(String(gap))) : b.more(rupees(String(-gap)))} /> : null}
        <Button kind={again ? 'text' : 'accent'} small={again} label={again ? b.passedChange : b.passed} onPress={() => setOpen(true)} style={again ? { alignSelf: 'flex-start' } : undefined} />
      </View>
    )
  return (
    <View style={{ gap: space.sm }}>
      <Field label={b.passedHow}>
        <Input accessibilityLabel={b.passedHow} value={amount} onChangeText={(v) => setAmount(digits(v))} keyboardType="decimal-pad" selectTextOnFocus />
      </Field>
      {go.isError ? <Notice text={go.error instanceof ApiError ? go.error.message : t.couldNotLoad} /> : null}
      <View style={styles.two}>
        <Button kind="secondary" label={t.back} disabled={go.isPending} onPress={() => setOpen(false)} style={{ flex: 1 }} />
        <Button kind="accent" label={b.keep} busy={go.isPending} disabled={go.isPending || amount === '' || !Number.isFinite(Number(amount))} onPress={() => go.mutate()} style={{ flex: 2 }} />
      </View>
    </View>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  two: { flexDirection: 'row', gap: space.sm },
})
