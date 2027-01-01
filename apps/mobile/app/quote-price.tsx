import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { num, rupees, show } from '../src/lib/approvals'
import { quoteQueries, recordQuote } from '../src/lib/quotes'
import { useSession } from '../src/lib/session'
import { digits, Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Card, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { font, space } from '../src/theme'

// MOB-59: what one supplier quoted, item by item. An item left empty was not quoted. GST is asked once for the whole
// quote (most print one); not said stays "not said", never a guess. Entered again, it replaces the prices before.

const GST = ['0', '5', '12', '18', '28'] as const

export default function QuotePrice() {
  const { t } = useWords()
  const p = t.quotes
  const { id, supplier } = useLocalSearchParams<{ id: string; supplier: string }>()
  const client = useQueryClient()
  const { me } = useSession()
  const read = useQuery({ ...quoteQueries(me?.user_id ?? '').one(id), enabled: !!me })
  const q = read.data
  const s = q?.suppliers.find((x) => x.rfq_vendor_id === supplier)
  const before = (line: string) => q?.lines.find((l) => l.id === line)?.quotes.find((c) => c.rfq_vendor_id === supplier)
  const [rates, setRates] = React.useState<Record<string, string>>({})
  const [gst, setGst] = React.useState<string | null>(null)
  const [includes, setIncludes] = React.useState<boolean | null>(null)
  const [days, setDays] = React.useState<string | null>(null)
  const rateOf = (line: string) => rates[line] ?? (before(line)?.rate_entered ? String(num(before(line)?.rate_entered)) : '')
  const first = q?.lines.map((l) => before(l.id)).find(Boolean)
  const shownGst = gst ?? (first?.gst_percent != null ? String(num(first.gst_percent)) : null)
  const shownIncludes = includes ?? first?.rate_includes_gst ?? null
  const shownDays = days ?? (s?.delivery_days != null ? String(s.delivery_days) : '')
  const quoted = (q?.lines ?? []).filter((l) => num(rateOf(l.id)) > 0)
  // An item priced before and now empty would silently keep its old price on the server.
  const emptied = (q?.lines ?? []).some((l) => before(l.id) && !(num(rateOf(l.id)) > 0))

  const save = async () => {
    await recordQuote(id, {
      vendor_id: s!.vendor_id,
      delivery_days: shownDays ? Number(shownDays) : null,
      valid_until: s!.valid_until,
      payment_days: s!.payment_days,
      their_ref: s!.their_ref,
      notes: s!.notes,
      lines: quoted.map((l) => {
        // Each item keeps its own GST unless it was chosen here.
        const old = before(l.id)
        const pct = gst ?? old?.gst_percent ?? shownGst
        const incl = includes ?? old?.rate_includes_gst ?? shownIncludes
        return { rfq_line_id: l.id, rate: rateOf(l.id), brand: old?.brand ?? null, remark: old?.remark ?? null, ...(pct == null ? {} : { gst_percent: pct }), ...(pct != null && num(pct) > 0 && incl != null ? { rate_includes_gst: incl } : {}) }
      }),
    })
    void client.invalidateQueries({ queryKey: ['quotes'] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () => (!quoted.length ? p.sayPrice : emptied ? p.sayEmptied : shownGst !== null && num(shownGst) > 0 && shownIncludes === null ? p.sayIncludes : null)

  return (
    <Screen>
      <BackHeader cat="material" title={s?.name ?? p.prices} subtitle={q ? [q.ref, p.prices].join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {read.isLoading ? <Loading label={t.loading} /> : null}
          {read.isError ? <Notice text={t.couldNotLoad} /> : null}
          {q && s ? (
            <>
              {q.lines.map((l) => (
                <Card key={l.id} style={styles.item}>
                  <Text style={font.strong}>{`${l.material} · ${show(l.quantity)} ${l.unit}`}</Text>
                  <Field label={t.place.rate(l.unit)} right={l.last_paid ? <Text style={font.small}>{`${t.lastPrice} ${rupees(l.last_paid.rate)}`}</Text> : null}>
                    <Input accessibilityLabel={`${l.material}: ${t.place.rate(l.unit)}`} keyboardType="decimal-pad" value={rateOf(l.id)} onChangeText={(v) => setRates({ ...rates, [l.id]: digits(v) })} placeholder={p.notQuoted} />
                  </Field>
                </Card>
              ))}
              <Field label="GST">
                <View style={styles.wrap}>
                  {GST.map((g) => (
                    <Chip key={g} label={`${g}%`} selected={shownGst === g} onPress={() => setGst(g)} />
                  ))}
                </View>
                {shownGst !== null && num(shownGst) > 0 ? (
                  <View style={styles.wrap}>
                    <Chip label={p.gstIn} selected={shownIncludes === true} onPress={() => setIncludes(true)} />
                    <Chip label={p.gstExtra} selected={shownIncludes === false} onPress={() => setIncludes(false)} />
                  </View>
                ) : null}
              </Field>
              <Field label={p.daysToCome}>
                <Input accessibilityLabel={p.daysToCome} keyboardType="number-pad" value={shownDays} onChangeText={(v) => setDays(v.replace(/\D/g, '').slice(0, 3))} />
              </Field>
            </>
          ) : null}
        </ScrollView>
        {q?.may_record && s ? <SaveBar save={save} check={check} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  item: { padding: 14, gap: space.md },
})
