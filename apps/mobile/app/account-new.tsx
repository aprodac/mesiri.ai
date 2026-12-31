import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from 'react-native'
import { useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { num } from '../src/lib/approvals'
import { newKey } from '../src/lib/mesiri'
import { addAccount } from '../src/lib/money'
import { useSite } from '../src/lib/session'
import { digits, Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Chip, Screen } from '../src/components/ui'
import { space } from '../src/theme'

// MOB-52: add a bank account, or the cash kept at a site. Live, never queued, like all money. Only the last 4 digits of
// a bank number are asked, the server keeps no more. IFSC, who holds it and the rarer kinds stay on the dashboard.

export default function AccountNew() {
  const { t } = useWords()
  const m = t.money
  const client = useQueryClient()
  const { places } = useSite()
  const [kind, setKind] = React.useState<'bank' | 'cash'>('bank')
  const [name, setName] = React.useState('')
  const [opening, setOpening] = React.useState('')
  const [picked, setPicked] = React.useState<string | null>(null)
  const [bank, setBank] = React.useState('')
  const [last4, setLast4] = React.useState('')
  const cash = kind === 'cash'
  const place = places.find((p) => p.site.id === picked) ?? (places.length === 1 ? places[0] : undefined)
  const several = new Set(places.map((p) => p.project.id)).size > 1

  // One key per entry as it reads: the same entry sent again is not a second account.
  const entry = JSON.stringify([kind, name, opening, place?.site.id, bank, last4])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) key.current = { entry, key: newKey() }

  const save = async () => {
    await addAccount(key.current.key, {
      name: name.trim(),
      account_type: kind,
      opening_balance: String(num(opening)),
      ...(cash ? { project_id: place?.project.id, site_id: place?.site.id } : { bank_name: bank.trim() || undefined, account_last4: last4 || undefined }),
    })
    for (const k of ['money', 'office']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () => (!name.trim() ? m.sayAccountName : cash && places.length && !place ? m.saySite : !cash && last4 && last4.length < 4 ? m.say4 : null)

  return (
    <Screen>
      <BackHeader cat="money" title={m.addAccount} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <Field label={m.kind}>
            <View style={styles.wrap}>
              <Chip label={m.kinds.bank} selected={!cash} onPress={() => setKind('bank')} />
              <Chip label={m.kinds.cash} selected={cash} onPress={() => setKind('cash')} />
            </View>
          </Field>
          <Field label={m.accountName}>
            <Input accessibilityLabel={m.accountName} value={name} onChangeText={setName} placeholder={m.accountHint[kind]} maxLength={80} />
          </Field>
          <Field label={m.inItNow}>
            <Input accessibilityLabel={m.inItNow} keyboardType="decimal-pad" value={opening} onChangeText={(v) => setOpening(digits(v))} placeholder="₹" />
          </Field>
          {cash && places.length ? (
            <Field label={m.whichSite}>
              <View style={styles.wrap}>
                {places.map((p) => (
                  <Chip key={p.site.id} label={several ? `${p.project.name} · ${p.site.name}` : p.site.name} selected={place?.site.id === p.site.id} onPress={() => setPicked(p.site.id)} />
                ))}
              </View>
            </Field>
          ) : null}
          {!cash ? (
            <>
              <Field label={m.bank}>
                <Input accessibilityLabel={m.bank} value={bank} onChangeText={setBank} maxLength={80} />
              </Field>
              <Field label={m.last4}>
                <Input accessibilityLabel={m.last4} keyboardType="number-pad" value={last4} onChangeText={(v) => setLast4(v.replace(/\D/g, '').slice(0, 4))} maxLength={4} />
              </Field>
            </>
          ) : null}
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
