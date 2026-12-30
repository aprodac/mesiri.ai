import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../../src/lib/i18n'
import { newKey } from '../../../src/lib/mesiri'
import { useOutbox } from '../../../src/lib/outbox'
import { useSite } from '../../../src/lib/session'
import { cubesQuery } from '../../../src/lib/quality'
import { OnePhoto, useCubeChip } from '../../../src/components/QualityRows'
import { useShortDate } from '../../../src/components/WorkRows'
import { Field, SaveBar, Stepper } from '../../../src/components/FormBits'
import { BackHeader, Loading, Notice, Screen, TimeChip } from '../../../src/components/ui'
import { font, space } from '../../../src/theme'

// MOB-36: one set of cubes: the lab's result when it is due, with a photo of the report. A wrong result is changed on
// the dashboard.

export default function CubePage() {
  const { t } = useWords()
  const q = t.quality
  const outbox = useOutbox()
  const date = useShortDate()
  const chip = useCubeChip()
  const { current } = useSite()
  const { id } = useLocalSearchParams<{ id: string }>()
  const list = useQuery({ ...cubesQuery(current?.project.id ?? '', current?.site.id ?? ''), enabled: !!current })
  const cube = list.data?.find((c) => c.id === id)
  const [strength, setStrength] = React.useState('')
  const [photo, setPhoto] = React.useState<string | null>(null)
  const key = React.useRef(newKey())
  const due = cube?.state === 'due' && cube.may.write ? cube.due_age : null
  // Held while "Saved" shows: the list, read again, already says the next test.
  const age = React.useRef<number | null>(null)
  if (due && age.current === null) age.current = due
  const save = () =>
    outbox.saveRecord({
      method: 'POST',
      path: `/quality/cubes/${id}/result`,
      key: key.current,
      body: { age: age.current, strength },
      photoUri: photo,
      photoField: 'file',
      title: `${cube?.title}: ${q.days(age.current as number)} ${strength} N/mm²`,
      place: current ? `${current.project.name} · ${current.site.name}` : '',
    })
  const results = cube ? ([[7, cube.strength_7], [28, cube.strength_28]] as const).filter(([, v]) => v) : []
  return (
    <Screen>
      <BackHeader cat="material" title={cube?.title ?? q.cubes} subtitle={cube ? [`M${cube.grade}`, q.cast(date(cube.cast_on)), cube.place_name].filter(Boolean).join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {list.isLoading ? <Loading label={t.loading} /> : null}
          {!cube && !list.isLoading ? <Notice text={t.couldNotLoad} /> : null}
          {cube ? <TimeChip {...chip(cube)} /> : null}
          {results.map(([days, v]) => <Text key={days} style={font.title}>{q.days(days)}: {v} N/mm²</Text>)}
          {age.current ? (
            <>
              <Field label={`${q.strengthAt(age.current)} (N/mm²)`}>
                <Stepper label={q.strengthAt(age.current)} value={strength} onChange={setStrength} step={0.5} max={200} />
              </Field>
              <OnePhoto label={q.reportPhoto} value={photo} onChange={setPhoto} />
            </>
          ) : null}
          {cube?.state === 'low' || cube?.state === 'early_low' ? <Notice text={q.lowMeans} /> : null}
        </ScrollView>
        {age.current ? <SaveBar save={save} check={() => (Number(strength) > 0 ? null : q.sayStrength)} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg, alignItems: 'stretch' } })
