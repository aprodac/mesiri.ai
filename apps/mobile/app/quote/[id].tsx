import * as React from 'react'
import { KeyboardAvoidingView, Linking, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { num, rupees, show } from '../../src/lib/approvals'
import { askAnother, askText, closeQuotes, markSent, orderFrom, quoteQueries, wontQuote, type QuoteSupplier } from '../../src/lib/quotes'
import { waysToOrder } from '../../src/lib/quote-ways'
import { waNumber } from '../../src/lib/suppliers'
import { useSession } from '../../src/lib/session'
import { useShortDate } from '../../src/components/WorkRows'
import { Field, Input, SaveBar } from '../../src/components/FormBits'
import { AddSupplier } from '../../src/components/AddSupplier'
import { AskFirst } from '../../src/components/TakeBack'
import { BackHeader, Button, Card, Chip, Loading, Notice, Screen, SectionHead, TimeChip } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-59: one quotation: send the message to each supplier, put in what they quoted, compare, and order. The order is
// the server's (its duplicate check, one order per supplier). Live, never queued.

export default function QuotePage() {
  const { t } = useWords()
  const p = t.quotes
  const { id } = useLocalSearchParams<{ id: string }>()
  const router = useRouter()
  const client = useQueryClient()
  const day = useShortDate()
  const { me } = useSession()
  const read = useQuery({ ...quoteQueries(me?.user_id ?? '').one(id), enabled: !!me })
  const q = read.data
  const ways = q?.may_award ? waysToOrder(q) : []
  const [chosen, setChosen] = React.useState<string | null>(null)
  const [why, setWhy] = React.useState('')
  const again = React.useRef(false)
  const way = ways.find((w) => w.id === chosen)
  const name = (rv: string) => q?.suppliers.find((s) => s.rfq_vendor_id === rv)?.name ?? ''
  const fresh = (keys: string[]) => keys.forEach((k) => void client.invalidateQueries({ queryKey: [k] }))

  const order = async () => {
    await orderFrom(id, { picks: way!.picks.map((x) => ({ rfq_line_id: x.line.id, vendor_id: x.supplier.vendor_id })), reason: way!.dearer.length ? why.trim() : null, confirm_duplicate: again.current })
    fresh(['quotes', 'approvals', 'approval', 'requests', 'orders', 'stock', 'office'])
    return { status: 'answered' as const, answer: null }
  }
  const ask = (s: QuoteSupplier) => {
    void Linking.openURL(`https://wa.me/${s.phone ? waNumber(s.phone) : ''}?text=${encodeURIComponent(askText(q!, me?.organization_name))}`)
    if (!s.sent_at) void markSent(id, s.rfq_vendor_id).then(() => fresh(['quotes'])).catch(() => undefined)
  }

  return (
    <Screen>
      <BackHeader cat="material" title={q?.ref ?? p.title} subtitle={q ? `${q.project_name} · ${q.site_name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={read.isRefetching} onRefresh={() => void read.refetch()} />}>
          {read.isLoading ? <Loading label={t.loading} /> : null}
          {read.isError ? <Notice text={read.error instanceof ApiError ? read.error.message : t.couldNotLoad} /> : null}
          {q ? (
            <>
              <View style={{ alignItems: 'flex-start', gap: space.sm }}>
                <TimeChip urgency={q.status === 'ready' ? 'today' : q.status === 'awarded' ? 'answered' : 'tomorrow'} label={p.status[q.status].toUpperCase()} />
                {q.due_date ? <Text style={font.small}>{p.due(day(q.due_date))}</Text> : null}
              </View>
              {q.status_note ? <Notice tone="info" text={q.status_note} /> : null}

              <View style={{ gap: space.sm }}>
                <SectionHead label={p.suppliers} count={q.suppliers.length} />
                <Card>
                  {q.suppliers.map((s, i) => (
                    <View key={s.rfq_vendor_id} style={[styles.block, i > 0 && styles.line]}>
                      <View style={styles.split}>
                        <Text style={[font.strong, { flex: 1 }]}>{s.name}</Text>
                        {s.total ? <Text style={font.figure}>{rupees(s.total)}</Text> : null}
                      </View>
                      <Text style={font.small}>
                        {[s.status === 'quoted' ? p.quotedFor(s.lines_quoted, q.lines.length) : s.status === 'declined' ? p.declined : s.sent_at ? p.asked(day(s.sent_at)) : p.notAsked, s.delivery_days != null && s.status === 'quoted' ? p.comesIn(s.delivery_days) : null].filter(Boolean).join(' · ')}
                      </Text>
                      {q.may_record ? (
                        <View style={styles.wrap}>
                          {s.status === 'invited' ? <Button small kind="secondary" label={s.sent_at ? p.askAgain : p.askOnWhatsApp} onPress={() => ask(s)} /> : null}
                          <Button small kind="secondary" label={s.status === 'quoted' ? p.changePrices : p.enterPrices} onPress={() => router.push({ pathname: '/quote-price', params: { id, supplier: s.rfq_vendor_id } })} />
                        </View>
                      ) : null}
                      {q.may_record && s.status === 'invited' ? <AskFirst label={p.wont} ask={p.wontAsk(s.name)} yes={p.wont} run={() => wontQuote(id, s.rfq_vendor_id).then(() => fresh(['quotes']))} /> : null}
                    </View>
                  ))}
                </Card>
                {q.may_edit ? <AddSupplier already={q.suppliers.map((s) => s.name)} add={(name) => askAnother(id, name).then(() => fresh(['quotes', 'suppliers']))} /> : null}
              </View>

              <View style={{ gap: space.sm }}>
                <SectionHead label={p.items} count={q.lines.length} />
                {q.lines.map((l) => (
                  <Card key={l.id}>
                    <View style={styles.block}>
                      <Text style={font.strong}>{`${l.material} · ${show(l.quantity)} ${l.unit}`}</Text>
                      {l.last_paid ? <Text style={font.small}>{`${t.lastPrice} ${rupees(l.last_paid.rate)} · ${l.last_paid.vendor_name}`}</Text> : null}
                    </View>
                    {l.quotes.map((c) => (
                      <View key={c.rfq_vendor_id} style={[styles.price, styles.line]}>
                        <Text style={[font.body, { flex: 1 }]}>{name(c.rfq_vendor_id)}</Text>
                        {c.lowest ? <Text style={[font.small, { color: colors.done }]}>{p.cheapest}</Text> : null}
                        {c.cost ? <Text style={font.figure}>{`${rupees(c.cost)} / ${l.unit}`}</Text> : null}
                      </View>
                    ))}
                    {!l.quotes.length ? <Text style={[font.small, styles.block]}>{p.noPrices}</Text> : null}
                  </Card>
                ))}
                {q.lines.some((l) => l.quotes.length) ? <Text style={font.small}>{p.costNote}</Text> : null}
              </View>

              {ways.length ? (
                <Field label={p.orderFrom}>
                  <View style={{ gap: space.sm }}>
                    {ways.map((w) => (
                      <Pressable
                        key={w.id}
                        accessibilityRole="radio"
                        accessibilityState={{ checked: chosen === w.id }}
                        accessibilityLabel={w.supplier?.name ?? p.eachCheapest}
                        onPress={() => {
                          setChosen(chosen === w.id ? null : w.id)
                          again.current = false
                        }}
                        style={[styles.way, chosen === w.id && styles.wayOn]}
                      >
                        <View style={{ flex: 1, gap: 2 }}>
                          <Text style={font.strong}>{w.supplier?.name ?? p.eachCheapest}</Text>
                          <Text style={font.small}>{p.itemsOf(w.picks.length, q.lines.length)}</Text>
                        </View>
                        <Text style={font.figure}>{rupees(String(w.total))}</Text>
                      </Pressable>
                    ))}
                  </View>
                </Field>
              ) : null}
              {way?.dearer.length ? (
                <Field label={p.whyDearer(way.dearer.join(', '))}>
                  <View style={styles.wrap}>
                    {p.whys.map((x) => (
                      <Chip key={x} label={x} selected={why === x} onPress={() => setWhy(x)} />
                    ))}
                  </View>
                  <Input accessibilityLabel={p.sayWhy} placeholder={t.orTypeIt} value={why} onChangeText={setWhy} maxLength={300} />
                </Field>
              ) : null}
              {q.may_cancel && !way ? <AskFirst label={p.close} ask={p.closeAsk} yes={p.close} run={() => closeQuotes(id).then(() => fresh(['quotes']))} /> : null}
            </>
          ) : null}
        </ScrollView>
        {way ? (
          <SaveBar
            label={t.place.go}
            save={order}
            check={() => (way.dearer.length && why.trim().length < 2 ? p.sayWhy : null)}
            onSaved={() => router.replace('/quotes')}
            extra={(e, retry) =>
              e instanceof ApiError && e.code === 'possible_duplicate' ? (
                <Button
                  kind="secondary"
                  label={t.place.anyway}
                  onPress={() => {
                    again.current = true
                    retry()
                  }}
                />
              ) : null
            }
          />
        ) : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  block: { gap: space.sm, paddingHorizontal: 14, paddingVertical: 12 },
  split: { flexDirection: 'row', gap: space.md },
  price: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingHorizontal: 14, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  way: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10, borderRadius: 14, borderWidth: 1.5, borderColor: colors.line, backgroundColor: colors.card },
  wayOn: { borderColor: colors.ink, backgroundColor: colors.brandSoft },
})
