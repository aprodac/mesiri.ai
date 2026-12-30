import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { newKey } from '../src/lib/mesiri'
import { amount } from '../src/lib/day'
import { useOutbox } from '../src/lib/outbox'
import { machinesQuery } from '../src/lib/site-ops'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { Input, SaveBar, Stepper } from '../src/components/FormBits'
import { BackHeader, Button, Card, Label, Loading, Notice, Screen, StateMark } from '../src/components/ui'
import { font, space } from '../src/theme'

// MOB-21: the machines' day at this site: hours worked, idle, broken down, diesel. The day's figures replace each
// other on the server (POST /equipment/logs), so saving twice, or again later, is always right.

interface Figures {
  worked: string
  idle: string
  broken: string
  why: string
  fuel: string
}
const EMPTY: Figures = { worked: '', idle: '', broken: '', why: '', fuel: '' }
const shown = (v: string | null) => (v === null || Number(v) === 0 ? '' : amount(v))

export default function MachinesPage() {
  const { t } = useWords()
  const m = t.machines
  const outbox = useOutbox()
  const router = useRouter()
  const { me } = useSession()
  const { current } = useSite()
  const date = todayFor(me)
  const day = useQuery({ ...machinesQuery(current?.project.id ?? '', current?.site.id ?? '', date), enabled: !!current })
  const rows = [
    ...(day.data?.items ?? [])
      .filter((x) => x.event_type === 'day_log')
      .map((x) => ({ id: x.equipment_id, name: x.machine, operator: x.operator_name, told: true, had: { worked: shown(x.worked_hours), idle: shown(x.idle_hours), broken: shown(x.breakdown_hours), why: x.breakdown_reason ?? '', fuel: shown(x.fuel_litres) } })),
    ...(day.data?.missing ?? []).map((x) => ({ id: x.id, name: x.name, operator: x.operator_name, told: false, had: EMPTY })),
  ]
  const [said, setSaid] = React.useState<Record<string, Figures>>({})
  const [open, setOpen] = React.useState<Record<string, boolean>>({})
  const changed = rows.filter((r) => said[r.id])
  const key = React.useRef(newKey())

  const save = () =>
    outbox.saveRecord({
      method: 'POST',
      path: '/equipment/logs',
      key: key.current,
      body: {
        occurred_date: date,
        source: 'api',
        lines: changed.map((r) => {
          const f = said[r.id]
          // A figure not typed is left out, so one saved earlier stays; one cleared goes as 0.
          const figure = (now: string, had: string) => (now === '' ? (had ? 0 : undefined) : Number(now))
          return {
            equipment_id: r.id,
            site_id: current?.site.id,
            worked_hours: figure(f.worked, r.had.worked),
            idle_hours: figure(f.idle, r.had.idle),
            breakdown_hours: figure(f.broken, r.had.broken),
            breakdown_reason: f.why.trim() || undefined,
            fuel_litres: figure(f.fuel, r.had.fuel),
          }
        }),
      },
      title: `${m.title}: ${changed.map((r) => `${r.name} ${said[r.id].worked || 0} h`).join(', ')}`,
      place: current ? `${current.project.name} · ${current.site.name}` : '',
    })
  const check = () => {
    if (!changed.length) return m.say
    const long = changed.find((r) => (Number(said[r.id].worked) || 0) + (Number(said[r.id].idle) || 0) + (Number(said[r.id].broken) || 0) > 24)
    return long ? m.tooLong(long.name) : null
  }

  return (
    <Screen>
      <BackHeader cat="machine" title={m.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {day.isLoading ? <Loading label={t.loading} /> : null}
          {day.isError ? <Notice text={t.couldNotLoad} /> : null}
          {day.isSuccess && !rows.length ? <Notice tone="info" text={m.none} /> : null}
          {rows.map((r) => {
            const f = said[r.id] ?? r.had
            const set = (v: Partial<Figures>) => setSaid((x) => ({ ...x, [r.id]: { ...f, ...v } }))
            const more = open[r.id] || !!f.idle || !!f.broken
            return (
              <Card key={r.id} style={styles.card}>
                <View style={styles.top}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.heading}>{r.name}</Text>
                    {r.operator ? <Label>{r.operator}</Label> : null}
                  </View>
                  <StateMark state={said[r.id] ? 'pending' : r.told ? 'done' : 'todo'} />
                </View>
                <Label tone="ink">{m.worked}</Label>
                <Stepper label={`${r.name}: ${m.worked}`} value={f.worked} onChange={(worked) => set({ worked })} unit={m.hours} max={24} />
                <Label tone="ink">{m.diesel}</Label>
                <Stepper label={`${r.name}: ${m.diesel}`} value={f.fuel} onChange={(fuel) => set({ fuel })} step={5} unit={m.litres} max={5000} />
                {more ? (
                  <>
                    <Label tone="ink">{m.idle}</Label>
                    <Stepper label={`${r.name}: ${m.idle}`} value={f.idle} onChange={(idle) => set({ idle })} unit={m.hours} max={24} />
                    <Label tone="ink">{m.broken}</Label>
                    <Stepper label={`${r.name}: ${m.broken}`} value={f.broken} onChange={(broken) => set({ broken })} unit={m.hours} max={24} />
                    {Number(f.broken) ? <Input accessibilityLabel={m.whyBroken} placeholder={m.whyBroken} value={f.why} onChangeText={(why) => set({ why })} maxLength={200} /> : null}
                  </>
                ) : null}
                <View style={styles.links}>
                  {more ? null : <Button small kind="text" label={m.more} onPress={() => setOpen((x) => ({ ...x, [r.id]: true }))} />}
                  <Button small kind="text" label={m.whereIs} onPress={() => router.push({ pathname: '/machine/[id]', params: { id: r.id } })} />
                </View>
              </Card>
            )
          })}
          {day.isSuccess ? <Button kind="secondary" label={m.came} onPress={() => router.push('/machine-came')} /> : null}
        </ScrollView>
        {rows.length ? <SaveBar save={save} check={check} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  card: { padding: space.md, gap: space.md },
  links: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between' },
  top: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
})
