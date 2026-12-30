import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { fetchRequest, num, placeOrder, rupees, show, suppliersQuery } from '../src/lib/approvals'
import { newKey } from '../src/lib/mesiri'
import { todayFor, useSession } from '../src/lib/session'
import { digits, Field, Input, SaveBar, Stepper } from '../src/components/FormBits'
import { BackHeader, Button, Card, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { font, space } from '../src/theme'

// MOB-34: a purchase order from a site's request: the supplier, how much of each and at what rate. Sent live, never
// queued. Something already ordered or asked for is said by the server, and ordered again only when the person says so.

const WHEN = [0, 1, 3, 7] as const

export default function PlaceOrder() {
  const { t } = useWords()
  const p = t.place
  const { request: id } = useLocalSearchParams<{ request: string }>()
  const router = useRouter()
  const client = useQueryClient()
  const { me } = useSession()
  const asked = useQuery({ queryKey: ['approval', 'material_request', id], queryFn: () => fetchRequest(id), enabled: !!me })
  const vendors = useQuery({ ...suppliersQuery, enabled: !!me })
  const r = asked.data
  const [supplier, setSupplier] = React.useState('')
  const [lines, setLines] = React.useState<Record<string, { quantity: string; rate: string }>>({})
  const [days, setDays] = React.useState<(typeof WHEN)[number] | null>(null)
  const again = React.useRef(false)

  // Filled once from the request: what is still to buy, the last rate paid and who it was from.
  const filled = React.useRef(false)
  React.useEffect(() => {
    if (!r || filled.current) return
    filled.current = true
    setLines(Object.fromEntries(r.lines.map((l) => [l.id, { quantity: String(num(l.to_buy) > 0 ? num(l.to_buy) : num(l.quantity)), rate: l.last_rate && (!l.last_rate.unit || l.last_rate.unit === l.unit) ? String(num(l.last_rate.unit_cost)) : '' }])))
    setSupplier(r.lines.map((l) => l.last_rate?.supplier).find(Boolean) ?? '')
  }, [r])
  const change = (line: string, what: Partial<{ quantity: string; rate: string }>) => setLines((old) => ({ ...old, [line]: { ...(old[line] ?? { quantity: '', rate: '' }), ...what } }))

  const typed = supplier.trim().toLowerCase()
  const known = (vendors.data ?? []).filter((v) => v.name.toLowerCase() !== typed && (!typed || v.name.toLowerCase().includes(typed))).slice(0, 5)
  const ordered = (r?.lines ?? []).filter((l) => num(lines[l.id]?.quantity) > 0)
  const total = ordered.reduce((sum, l) => sum + num(lines[l.id].quantity) * num(lines[l.id].rate), 0)
  const can = !!r && r.may_decide && r.status === 'waiting' && !r.follows_order

  const entry = JSON.stringify([supplier, lines, days])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) {
    key.current = { entry, key: newKey() }
    again.current = false
  }
  const save = async () => {
    const at = new Date(`${todayFor(me)}T12:00:00Z`)
    at.setUTCDate(at.getUTCDate() + (days ?? 0))
    await placeOrder(key.current.key, {
      project_id: r!.project_id,
      site_id: r!.site_id,
      supplier: supplier.trim(),
      expected_date: days === null ? null : at.toISOString().slice(0, 10),
      confirm_duplicate: again.current,
      lines: ordered.map((l) => ({ material_id: l.material_id, unit_id: l.unit_id, quantity: lines[l.id].quantity, rate: lines[l.id].rate.trim() ? lines[l.id].rate : null, request_line_id: l.id })),
    })
    for (const k of ['approvals', 'approval', 'requests', 'orders', 'stock', 'office']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () => (typed.length < 2 ? p.sayWho : !ordered.length ? p.sayHow : null)

  return (
    <Screen>
      <BackHeader cat="material" title={p.title} subtitle={r ? [r.ref, r.project_name, r.site_name].filter(Boolean).join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {asked.isLoading ? <Loading label={t.loading} /> : null}
          {asked.isError ? <Notice text={asked.error instanceof ApiError ? asked.error.message : t.couldNotLoad} /> : null}
          {r && !can ? <Notice tone="info" text={t.alreadyDecided} /> : null}
          {r && can ? (
            <>
              <Field label={p.who}>
                <Input accessibilityLabel={p.who} value={supplier} onChangeText={setSupplier} maxLength={120} />
                <View style={styles.wrap}>
                  {known.map((v) => (
                    <Chip key={v.id} label={v.name} onPress={() => setSupplier(v.name)} />
                  ))}
                </View>
              </Field>
              {r.lines.map((l) => {
                const unit = l.unit_name || l.unit
                return (
                  <Card key={l.id}>
                    <View style={styles.line}>
                      <Text style={font.strong}>{l.material}</Text>
                      <Stepper label={`${l.material}: ${p.howMuch}`} value={lines[l.id]?.quantity ?? ''} onChange={(v) => change(l.id, { quantity: v })} unit={unit} />
                      <Field label={p.rate(unit)} right={l.last_rate ? <Text style={font.small}>{`${t.lastPrice} ${rupees(l.last_rate.unit_cost)}`}</Text> : null}>
                        <Input accessibilityLabel={`${l.material}: ${p.rate(unit)}`} keyboardType="decimal-pad" value={lines[l.id]?.rate ?? ''} onChangeText={(v) => change(l.id, { rate: digits(v) })} placeholder={p.noRate} />
                      </Field>
                      {num(l.at_site) ? <Text style={font.small}>{`${t.atSite}: ${show(l.at_site)} ${unit}`}</Text> : null}
                    </View>
                  </Card>
                )
              })}
              <Field label={p.when}>
                <View style={styles.wrap}>
                  {WHEN.map((d) => (
                    <Chip key={d} label={p.whens[d]} selected={days === d} onPress={() => setDays(days === d ? null : d)} />
                  ))}
                </View>
              </Field>
              {total > 0 ? <Text style={font.title}>{p.total(rupees(total))}</Text> : null}
              {r.requested_by_name ? <Text style={font.small}>{t.askerIsTold(r.requested_by_name)}</Text> : null}
            </>
          ) : null}
        </ScrollView>
        {can ? (
          <SaveBar
            label={p.go}
            save={save}
            check={check}
            onSaved={() => router.replace('/approvals')}
            extra={(e, retry) =>
              e instanceof ApiError && e.code === 'possible_duplicate' ? (
                <Button
                  kind="secondary"
                  label={p.anyway}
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
  line: { padding: 14, gap: space.md },
})
