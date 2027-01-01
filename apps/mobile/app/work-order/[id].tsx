import * as React from 'react'
import { KeyboardAvoidingView, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { rupees, show } from '../../src/lib/approvals'
import { buzz } from '../../src/lib/buzz'
import { newKey } from '../../src/lib/mesiri'
import { useOutbox } from '../../src/lib/outbox'
import { todayFor, useSession } from '../../src/lib/session'
import { countTold, decideMeasured, mayMeasure, measurePath, toldWorkQuery, workOrderQuery, type OrderLine } from '../../src/lib/work-orders'
import { dayAfter } from '../../src/components/AskParts'
import { AskFirst } from '../../src/components/TakeBack'
import { Field, Input, SaveBar, Stepper } from '../../src/components/FormBits'
import { Progress, useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Card, Chip, Label, Loading, Notice, Screen, SectionHead } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-67: one subcontractor's work: each line's done against agreed. Tap a line to say how much more is done (kept for
// no signal like every form); what the subcontractor told is checked here, and work already told is counted in a tap.

const SHOWN = 15

export default function WorkOrderPage() {
  const { t } = useWords()
  const s = t.subs
  const { id } = useLocalSearchParams<{ id: string }>()
  const { me } = useSession()
  const outbox = useOutbox()
  const client = useQueryClient()
  const day = useShortDate()
  const today = todayFor(me)
  const order = useQuery({ ...workOrderQuery(id), enabled: !!me && !!id })
  const w = order.data
  const can = !!w && mayMeasure(w)
  const told = useQuery({ ...toldWorkQuery(id), enabled: can })
  const [line, setLine] = React.useState<OrderLine | null>(null)
  const [f, setF] = React.useState({ qty: '', on: today, note: '' })
  const key = React.useRef(newKey())
  const fresh = () => client.invalidateQueries({ queryKey: ['work-orders'] })
  const act = useMutation({
    mutationFn: (run: () => Promise<unknown>) => run(),
    retry: false,
    networkMode: 'always',
    onSuccess: () => buzz('saved'),
    onError: () => buzz('wrong'),
    onSettled: () => void fresh(),
  })
  const open = (x: OrderLine) => {
    key.current = newKey()
    setF({ qty: '', on: today, note: '' })
    setLine(x)
  }
  const save = () =>
    outbox.saveRecord({
      method: 'POST',
      path: measurePath(id),
      key: key.current,
      body: { line_id: line!.id, quantity: f.qty, measured_on: f.on, notes: f.note.trim() || null },
      title: `${w!.vendor_name}: ${f.qty} ${line!.unit} ${line!.description}`,
      place: w!.ref,
    })
  const over = line && Number(f.qty) > Number(line.remaining)
  const waits = w?.measurements.filter((m) => m.status === 'proposed') ?? []
  const done = w?.measurements.filter((m) => m.status === 'confirmed').slice(0, SHOWN) ?? []
  const money = w?.with_money ? ([[s.value, w.totals.value], [s.billed, w.totals.billed], [s.paid, w.totals.paid], [s.toPay, w.totals.payable_now]] as const) : []

  return (
    <Screen>
      <BackHeader cat="work" title={w?.vendor_name ?? s.title} subtitle={w ? [w.ref, w.title].filter(Boolean).join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={order.isRefetching} onRefresh={() => void Promise.all([order.refetch(), told.refetch()])} />}>
          {order.isLoading ? <Loading label={t.loading} /> : null}
          {order.isError ? <Notice text={order.error instanceof ApiError ? order.error.message : t.couldNotLoad} /> : null}
          {w && line ? (
            <>
              <View style={{ gap: 2 }}>
                <Text style={font.title}>{line.description}</Text>
                <Text style={font.body}>{`${s.doneOf(show(line.measured), show(line.quantity), line.unit)} · ${s.left(show(line.remaining), line.unit)}`}</Text>
              </View>
              <Field label={s.more}>
                <Stepper label={s.more} value={f.qty} onChange={(qty) => setF({ ...f, qty })} unit={line.unit} />
              </Field>
              {over ? <Notice text={s.over(show(line.remaining), line.unit)} /> : null}
              <Field label={s.when}>
                <View style={styles.wrap}>
                  <Chip label={t.today} selected={f.on === today} onPress={() => setF({ ...f, on: today })} />
                  <Chip label={s.yesterday} selected={f.on !== today} onPress={() => setF({ ...f, on: dayAfter(today, -1) })} />
                </View>
              </Field>
              <Field label={t.note}>
                <Input accessibilityLabel={t.note} value={f.note} onChangeText={(note) => setF({ ...f, note })} multiline maxLength={500} />
              </Field>
              <Button small kind="text" label={t.back} onPress={() => setLine(null)} style={{ alignSelf: 'flex-start' }} />
            </>
          ) : null}
          {w && !line ? (
            <>
              {act.isError ? <Notice text={act.error instanceof ApiError ? act.error.message : t.couldNotLoad} /> : null}
              <View style={styles.part}>
                <SectionHead label={s.agreed} />
                {can ? <Text style={font.small}>{s.tapLine}</Text> : null}
                <Card>
                  {w.lines.map((x, i) => {
                    const sum = s.doneOf(show(x.measured), show(x.quantity), x.unit)
                    return (
                      <Pressable key={x.id} disabled={!can} accessibilityRole="button" accessibilityLabel={`${x.description}. ${sum}`} onPress={() => open(x)} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                        <View style={{ flex: 1, gap: 6 }}>
                          <Text style={font.strong}>{x.description}</Text>
                          <Progress value={Number(x.quantity) ? (Number(x.measured) / Number(x.quantity)) * 100 : 0} warn={x.over_agreed} />
                          <Text style={font.small}>{x.over_agreed ? `${sum} · ${s.moreThanAgreed}` : sum}</Text>
                        </View>
                        {can ? <ChevronRight size={18} color={colors.muted} /> : null}
                      </Pressable>
                    )
                  })}
                </Card>
              </View>
              {waits.length ? (
                <View style={styles.part}>
                  <SectionHead label={s.toCheck} count={waits.length} />
                  <Card>
                    {waits.map((m, i) => (
                      <View key={m.id} style={[styles.box, i > 0 && styles.line]}>
                        <Text style={font.strong}>{`${show(m.quantity)} ${m.unit} ${m.description}`}</Text>
                        <Text style={font.small}>{[day(m.measured_on), m.who, m.notes].filter(Boolean).join(' · ')}</Text>
                        <View style={styles.wrap}>
                          <Button small kind="secondary" label={s.right} disabled={act.isPending} onPress={() => act.mutate(() => decideMeasured(m.id, 'confirm'))} />
                          <Button small kind="secondary" label={s.notRight} disabled={act.isPending} onPress={() => act.mutate(() => decideMeasured(m.id, 'reject'))} />
                        </View>
                      </View>
                    ))}
                  </Card>
                </View>
              ) : null}
              {told.data?.length ? (
                <View style={styles.part}>
                  <SectionHead label={s.told} count={told.data.length} />
                  <Text style={font.small}>{s.toldNote}</Text>
                  <Card>
                    {told.data.slice(0, SHOWN).map((x, i) => (
                      <View key={x.activity_quantity_id} style={[styles.box, i > 0 && styles.line]}>
                        <Text style={font.strong}>{`${show(x.quantity)} ${x.unit} ${x.work ?? ''}`}</Text>
                        <Text style={font.small}>{[day(x.date), x.line].filter(Boolean).join(' · ')}</Text>
                        <Button small kind="secondary" label={s.count} disabled={act.isPending} onPress={() => act.mutate(() => countTold(id, x))} style={{ alignSelf: 'flex-start' }} />
                      </View>
                    ))}
                  </Card>
                </View>
              ) : null}
              {done.length ? (
                <View style={styles.part}>
                  <SectionHead label={s.measured} />
                  <Card>
                    {done.map((m, i) => (
                      <View key={m.id} style={[styles.box, i > 0 && styles.line]}>
                        <Text style={font.strong}>{`${show(m.quantity)} ${m.unit} ${m.description}`}</Text>
                        <Text style={font.small}>{[day(m.measured_on), m.who, m.notes].filter(Boolean).join(' · ')}</Text>
                        {can ? <AskFirst label={s.takeOff} ask={s.takeOffAsk(`${show(m.quantity)} ${m.unit}`)} yes={s.takeOffYes} run={async () => { await decideMeasured(m.id, 'remove'); await fresh() }} /> : null}
                      </View>
                    ))}
                  </Card>
                </View>
              ) : null}
              {money.length ? (
                <Card style={{ padding: space.md, gap: space.sm }}>
                  {money.map(([name, v]) => (
                    <View key={name} style={styles.two}>
                      <Text style={font.body}>{name}</Text>
                      <Text style={font.figure}>{rupees(v)}</Text>
                    </View>
                  ))}
                </Card>
              ) : null}
              {w.team.days ? <Text style={font.small}>{s.team(show(w.team.man_days), w.team.days)}</Text> : null}
              {w.terms ? (
                <View style={{ gap: 2 }}>
                  <Label>{s.terms}</Label>
                  <Text style={font.body}>{w.terms}</Text>
                </View>
              ) : null}
            </>
          ) : null}
        </ScrollView>
        {line ? <SaveBar key={line.id} save={save} check={() => (Number(f.qty) > 0 ? null : t.entry.sayHowMuch)} onSaved={() => { setLine(null); void fresh() }} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  part: { gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: 14 },
  box: { padding: 14, gap: space.sm },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  two: { flexDirection: 'row', justifyContent: 'space-between', gap: space.md },
})
