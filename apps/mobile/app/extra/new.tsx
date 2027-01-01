import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { num, rupees, show, type WorkLine } from '../../src/lib/approvals'
import { addExtra, WORK_UNITS } from '../../src/lib/extra'
import { kept } from '../../src/lib/kept'
import { fetchUnits, newKey } from '../../src/lib/mesiri'
import { useSession, useSite } from '../../src/lib/session'
import { digits, Field, Input, SaveBar, Stepper } from '../../src/components/FormBits'
import { PickLine } from '../../src/components/PickLine'
import { BackHeader, Button, Chip, Screen } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-68: extra work the client just asked for. What it is and one price are enough; a quantity, our cost and the days
// are there when known. Sent live: it is money, and a refusal has to be seen.

export default function NewExtraWork() {
  const { t } = useWords()
  const e = t.extra
  const { me } = useSession()
  const { current } = useSite()
  const client = useQueryClient()
  const units = useQuery({ queryKey: ['units'], queryFn: kept('units', fetchUnits), enabled: !!me, staleTime: 60 * 60_000 })
  const [f, setF] = React.useState({ kind: 'new' as 'new' | 'more', title: '', unit: 'ls', quantity: '1', rate: '', cost: '', days: '', who: '', told: false })
  const [line, setLine] = React.useState<WorkLine | null>(null)
  const set = (x: Partial<typeof f>) => setF((y) => ({ ...y, ...x }))
  const more = f.kind === 'more'
  const unit = more ? line?.unit ?? '' : f.unit
  const one = !more && f.unit === 'ls'
  const quantity = one ? '1' : f.quantity
  const known = new Set(units.data?.items.map((u) => u.code))
  const choices = WORK_UNITS.filter((u) => u === 'ls' || !units.data || known.has(u))
  const total = num(quantity) * num(f.rate)

  const entry = JSON.stringify([f, line?.id])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) key.current = { entry, key: newKey() }
  const save = async () => {
    await addExtra(key.current.key, current!.project.id, {
      kind: f.kind,
      title: f.title.trim(),
      line_id: more ? line!.id : null,
      site_id: current!.site.id,
      unit: more ? null : f.unit,
      quantity,
      client_rate: f.rate,
      cost_estimate: f.cost || null,
      days_added: num(f.days) ? Math.round(num(f.days)) : null,
      asked_by: f.who.trim() || null,
      send: f.told,
    })
    void client.invalidateQueries({ queryKey: ['extra'] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () => (f.title.trim().length < 2 ? e.sayWhat : more && !line ? e.sayWork : !(num(quantity) > 0) ? t.entry.sayHowMuch : !(num(f.rate) > 0) ? e.sayPrice : null)

  return (
    <Screen>
      <BackHeader cat="money" title={e.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <Field label={e.what}>
            <Input accessibilityLabel={e.what} placeholder={e.whatHint} value={f.title} onChangeText={(title) => set({ title })} maxLength={300} multiline />
          </Field>
          <View style={styles.wrap}>
            <Chip label={e.newWork} selected={!more} onPress={() => set({ kind: 'new' })} />
            <Chip label={e.moreWork} selected={more} onPress={() => set({ kind: 'more' })} />
          </View>
          {more ? (
            <Field label={e.whichWork} right={line ? <Button small kind="text" label={e.change} onPress={() => setLine(null)} /> : null}>
              {line ? (
                <Text style={font.strong}>{[line.boq_code, line.work].filter(Boolean).join(' · ')}</Text>
              ) : (
                <PickLine
                  projectId={current?.project.id ?? ''}
                  onPick={(l) => {
                    setLine(l)
                    set({ rate: num(l.client_rate) ? show(l.client_rate) : f.rate })
                  }}
                />
              )}
            </Field>
          ) : (
            <View style={styles.wrap}>
              {choices.map((u) => (
                <Chip key={u} label={u === 'ls' ? e.lumpSum : u} selected={f.unit === u} onPress={() => set({ unit: u })} />
              ))}
            </View>
          )}
          {one || (more && !line) ? null : (
            <Field label={e.howMuch}>
              <Stepper label={e.howMuch} value={f.quantity} onChange={(q) => set({ quantity: q })} unit={unit || undefined} />
            </Field>
          )}
          <Field label={one || !unit ? e.price : e.rate(unit)}>
            <Input accessibilityLabel={e.price} keyboardType="decimal-pad" placeholder="₹" value={f.rate} onChangeText={(v) => set({ rate: digits(v) })} />
          </Field>
          {total > 0 && !one ? <Text style={font.title}>{e.total(rupees(total))}</Text> : null}
          <Field label={e.cost}>
            <Input accessibilityLabel={e.cost} keyboardType="decimal-pad" placeholder={e.optional} value={f.cost} onChangeText={(v) => set({ cost: digits(v) })} />
          </Field>
          <Field label={e.days}>
            <Stepper label={e.days} value={f.days} onChange={(days) => set({ days })} max={1000} />
          </Field>
          <Field label={e.askedBy}>
            <Input accessibilityLabel={e.askedBy} placeholder={e.optional} value={f.who} onChangeText={(who) => set({ who })} maxLength={120} />
          </Field>
          <Field label={e.told}>
            <View style={styles.wrap}>
              <Chip label={e.notYet} selected={!f.told} onPress={() => set({ told: false })} />
              <Chip label={e.toldYes} selected={f.told} onPress={() => set({ told: true })} />
            </View>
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
