import * as React from 'react'
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Camera, X } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { newKey } from '../../src/lib/mesiri'
import { amount } from '../../src/lib/day'
import { useOutbox } from '../../src/lib/outbox'
import { takePhoto } from '../../src/lib/photo'
import { ordersQuery, stopOrder, type Order } from '../../src/lib/site-ops'
import { todayFor, useSession, useSite } from '../../src/lib/session'
import { OrderChip } from '../../src/components/OrderRow'
import { Field, Input, SaveBar, Stepper } from '../../src/components/FormBits'
import { BackHeader, Button, Card, Chip, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-20: a delivery against its order. Every line opens on what is still to come, so "all came" is one tap; less,
// more or turned away is a tap on its line. Saved as the dashboard's "Material came" (POST …/receive), through the
// outbox: the server answers the same key once (MOB-12), so a weak signal can't bring it in twice.
// MOB-42: the office can also cancel it, or close it when the rest will not come (live, with the reason).

export default function OrderPage() {
  const { t } = useWords()
  const router = useRouter()
  const o = t.orders
  const outbox = useOutbox()
  const { me } = useSession()
  const { current } = useSite()
  const { id } = useLocalSearchParams<{ id: string }>()
  const list = useQuery({ ...ordersQuery(current?.project.id ?? '', current?.site.id ?? ''), enabled: !!current })
  const found = list.data?.find((x) => x.id === id)
  // Held while the page is open: once everything came it leaves the list.
  const [order, setOrder] = React.useState<Order | null>(null)
  React.useEffect(() => {
    if (found) setOrder((old) => old ?? found)
  }, [found])

  const client = useQueryClient()
  const [stopping, setStopping] = React.useState<'cancel' | 'close' | null>(null)
  const [why, setWhy] = React.useState('')
  const may = found?.may_cancel ? 'cancel' : found?.may_close ? 'close' : null
  const stop = async () => {
    await stopOrder(id, stopping!, why.trim())
    for (const k of ['orders', 'requests', 'approvals', 'approval', 'stock', 'office']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const [came, setCame] = React.useState<Record<string, string>>({})
  const [bad, setBad] = React.useState<Record<string, { quantity: string; why: string }>>({})
  const [challan, setChallan] = React.useState('')
  const [photo, setPhoto] = React.useState<string | null>(null)
  const [camera, setCamera] = React.useState(false)
  const key = React.useRef(newKey())
  const extra = React.useRef(false)

  const lines = (order?.lines ?? []).filter((l) => Number(l.pending) > 0)
  const cameOf = (line: { id: string; pending: string }) => came[line.id] ?? amount(line.pending)
  const badOf = (lineId: string) => Number(bad[lineId]?.quantity) || 0

  const save = () =>
    outbox.saveRecord({
      method: 'POST',
      path: `/procurement/orders/${id}/receive`,
      key: key.current,
      body: {
        occurred_date: todayFor(me),
        challan_no: challan.trim() || null,
        confirm_extra: extra.current,
        lines: lines
          .map((l) => ({ line_id: l.id, quantity: Number(cameOf(l)) || 0, rejected: badOf(l.id), rejected_reason: badOf(l.id) ? bad[l.id].why.trim() : null }))
          .filter((l) => l.quantity + l.rejected > 0),
      },
      photoUri: photo,
      photoField: 'challan_photo',
      title: `${order?.ref}: ${lines.filter((l) => Number(cameOf(l)) > 0).map((l) => `${cameOf(l)} ${l.unit} ${l.material}`).join(', ')}`,
      place: order ? `${current?.project.name ?? ''} · ${order.site_name}` : '',
    })
  const check = () => {
    if (!lines.some((l) => (Number(cameOf(l)) || 0) + badOf(l.id) > 0)) return o.sayCame
    if (lines.some((l) => badOf(l.id) && bad[l.id].why.trim().length < 2)) return o.sayWhyBad
    return null
  }
  const snap = async () => {
    setCamera(false)
    try {
      setPhoto((await takePhoto('camera')) ?? photo)
    } catch {
      setCamera(true)
    }
  }

  return (
    <Screen>
      <BackHeader cat="material" title={order?.vendor_name ?? o.coming} subtitle={order ? `${order.ref} · ${order.site_name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {list.isLoading ? <Loading label={t.loading} /> : null}
          {!order && !list.isLoading ? <Notice tone="info" text={list.isError ? t.couldNotLoad : o.gone} /> : null}
          {order ? (
            <>
              <View style={{ alignItems: 'flex-start', gap: space.sm }}>
                <OrderChip order={order} today={todayFor(me)} />
                {order.notes ? <Text style={font.body}>{order.notes}</Text> : null}
                {order.vendor_id ? <Button small kind="secondary" label={t.suppliers.reach} onPress={() => router.push({ pathname: '/supplier/[id]', params: { id: order.vendor_id as string } })} /> : null}
              </View>
              {stopping ? (
                <Field label={stopping === 'cancel' ? o.whyCancel : o.whyClose}>
                  <Input accessibilityLabel={stopping === 'cancel' ? o.whyCancel : o.whyClose} value={why} onChangeText={setWhy} maxLength={300} multiline />
                </Field>
              ) : null}
              {order.may_receive && !stopping ? <Text style={font.small}>{o.lead}</Text> : null}
              {(stopping ? [] : lines).map((l) => {
                const turned = bad[l.id]
                return (
                  <Card key={l.id} style={styles.line}>
                    <View style={{ gap: 2 }}>
                      <Text style={font.heading}>{l.material}</Text>
                      <Label>
                        {o.toCome(`${amount(l.pending)} ${l.unit}`)}
                        {Number(l.received) ? ` · ${o.cameBefore(`${amount(l.received)} ${l.unit}`)}` : ''}
                      </Label>
                    </View>
                    {order.may_receive ? (
                      <>
                        <Stepper label={`${o.came}: ${l.material}`} value={cameOf(l)} onChange={(v) => setCame((x) => ({ ...x, [l.id]: v }))} unit={l.unit} />
                        {turned ? (
                          <View style={{ gap: space.sm }}>
                            <Label tone="ink">{o.turnedAway}</Label>
                            <Stepper label={`${o.turnedAway}: ${l.material}`} value={turned.quantity} onChange={(quantity) => setBad((x) => ({ ...x, [l.id]: { ...turned, quantity } }))} unit={l.unit} />
                            <View style={styles.wrap}>
                              {o.whyBad.map((w) => (
                                <Chip key={w} label={w} selected={turned.why === w} onPress={() => setBad((x) => ({ ...x, [l.id]: { ...turned, why: w } }))} />
                              ))}
                            </View>
                            <Input accessibilityLabel={o.sayWhyBad} placeholder={t.orTypeIt} value={turned.why} onChangeText={(why) => setBad((x) => ({ ...x, [l.id]: { ...turned, why } }))} />
                          </View>
                        ) : (
                          <Button small kind="text" label={o.someBad} onPress={() => setBad((x) => ({ ...x, [l.id]: { quantity: '', why: '' } }))} style={{ alignSelf: 'flex-start' }} />
                        )}
                      </>
                    ) : null}
                  </Card>
                )
              })}
              {stopping ? null : order.may_receive ? (
                <>
                  <Field label={o.challan}>
                    <Input accessibilityLabel={o.challan} value={challan} onChangeText={setChallan} maxLength={60} />
                  </Field>
                  {photo ? (
                    <Pressable accessibilityRole="button" accessibilityLabel={o.dropPhoto} onPress={() => setPhoto(null)} style={styles.photo}>
                      <Camera size={18} color={colors.done} strokeWidth={2} />
                      <Text style={[font.strong, { flex: 1 }]}>{o.photoTaken}</Text>
                      <X size={18} color={colors.muted} />
                    </Pressable>
                  ) : (
                    <Button kind="secondary" label={o.challanPhoto} icon={<Camera size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void snap()} />
                  )}
                  {camera ? <Notice text={t.cameraDenied} /> : null}
                </>
              ) : (
                <Notice tone="info" text={o.notYours} />
              )}
              {may && !stopping ? <Button small kind="text" label={may === 'cancel' ? o.cancelOrder : o.closeOrder} onPress={() => setStopping(may)} style={{ alignSelf: 'flex-start' }} /> : null}
            </>
          ) : null}
        </ScrollView>
        {stopping ? <SaveBar label={stopping === 'cancel' ? o.cancelOrder : o.closeOrder} save={stop} check={() => (why.trim().length < 2 ? (stopping === 'cancel' ? o.whyCancel : o.whyClose) : null)} /> : order?.may_receive && lines.length ? (
          <SaveBar
            label={o.saveCame}
            save={save}
            check={check}
            extra={(e, again) =>
              e instanceof ApiError && e.code === 'more_than_ordered' ? (
                <Button
                  kind="secondary"
                  label={o.saveExtra}
                  onPress={() => {
                    extra.current = true
                    again()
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
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  line: { padding: space.md, gap: space.md },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  photo: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 54, paddingHorizontal: space.md, borderRadius: 14, backgroundColor: colors.doneSoft },
})
