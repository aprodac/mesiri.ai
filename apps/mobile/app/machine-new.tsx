import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from 'react-native'
import { useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { num } from '../src/lib/approvals'
import { newKey } from '../src/lib/mesiri'
import { useOutbox } from '../src/lib/outbox'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { digits, Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Chip, Screen } from '../src/components/ui'
import { space } from '../src/theme'

// MOB-50: a machine the company did not have in its list came to this site (POST /equipment, the dashboard's own).
// Only its name is needed; the hire company and the rent when they are known. Through the outbox, like the day's hours.

const PER = ['hour', 'day', 'month'] as const

export default function MachineNew() {
  const { t } = useWords()
  const m = t.machines
  const outbox = useOutbox()
  const client = useQueryClient()
  const { me } = useSession()
  const { current } = useSite()
  const [name, setName] = React.useState('')
  const [hired, setHired] = React.useState(true)
  const [from, setFrom] = React.useState('')
  const [rent, setRent] = React.useState('')
  const [per, setPer] = React.useState<(typeof PER)[number]>('hour')
  const [vehicle, setVehicle] = React.useState(false)
  const [number, setNumber] = React.useState('')
  // A changed entry is a new one (the server refuses the same key with other words); the same sent again is not.
  const entry = JSON.stringify([name, hired, from, rent, per, vehicle, number])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) key.current = { entry, key: newKey() }

  const save = async () => {
    const today = todayFor(me)
    const sent = await outbox.saveRecord({
      method: 'POST',
      path: '/equipment',
      key: key.current.key,
      body: {
        name: name.trim(),
        kind: vehicle ? 'vehicle' : 'machine',
        ownership: hired ? 'hired' : 'owned',
        site_id: current?.site.id,
        ...(hired ? { hire_company: from.trim() || undefined, on_hire_from: today, ...(num(rent) > 0 ? { rate: rent, rate_unit: per } : {}) } : {}),
        registration_no: (vehicle && number.trim()) || undefined,
      },
      title: `${m.newTitle}: ${name.trim()}`,
      place: current ? `${current.project.name} · ${current.site.name}` : '',
    })
    void client.invalidateQueries({ queryKey: ['machines'] })
    return sent
  }

  return (
    <Screen>
      <BackHeader cat="machine" title={m.newTitle} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <Field label={m.name}>
            <Input accessibilityLabel={m.name} value={name} onChangeText={setName} placeholder={m.namePlaceholder} maxLength={80} />
            <View style={styles.wrap}>
              <Chip label={m.vehicle} selected={vehicle} onPress={() => setVehicle(!vehicle)} />
            </View>
          </Field>
          {vehicle ? (
            <Field label={m.regNo}>
              <Input accessibilityLabel={m.regNo} value={number} onChangeText={setNumber} autoCapitalize="characters" maxLength={40} />
            </Field>
          ) : null}
          <Field label={m.whose}>
            <View style={styles.wrap}>
              <Chip label={m.hired} selected={hired} onPress={() => setHired(true)} />
              <Chip label={m.owned} selected={!hired} onPress={() => setHired(false)} />
            </View>
          </Field>
          {hired ? (
            <>
              <Field label={m.hireFrom}>
                <Input accessibilityLabel={m.hireFrom} value={from} onChangeText={setFrom} maxLength={120} />
              </Field>
              <Field label={m.rent}>
                <Input accessibilityLabel={m.rent} keyboardType="decimal-pad" value={rent} onChangeText={(v) => setRent(digits(v))} placeholder="₹" />
                <View style={styles.wrap}>
                  {PER.map((p) => (
                    <Chip key={p} label={m.per[p]} selected={per === p} onPress={() => setPer(p)} />
                  ))}
                </View>
              </Field>
            </>
          ) : null}
        </ScrollView>
        <SaveBar save={save} check={() => (name.trim() ? null : m.sayName)} />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
