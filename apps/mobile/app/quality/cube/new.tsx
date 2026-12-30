import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../../src/lib/i18n'
import { newKey } from '../../../src/lib/mesiri'
import { useOutbox } from '../../../src/lib/outbox'
import { todayFor, useSession, useSite } from '../../../src/lib/session'
import { qualityOptionsQuery } from '../../../src/lib/quality'
import { PlaceChips } from '../../../src/components/QualityRows'
import { useShortDate } from '../../../src/components/WorkRows'
import { Field, Input, SaveBar } from '../../../src/components/FormBits'
import { BackHeader, Chip, Screen } from '../../../src/components/ui'
import { font, space } from '../../../src/theme'

// MOB-36: cubes cast today: what was poured, its grade, when. Mesiri says when the 7 and 28 day tests fall due.

const GRADES = [20, 25, 30, 35, 40]
const DAYS = [0, 1, 2, 3]

export default function NewCube() {
  const { t } = useWords()
  const q = t.quality
  const outbox = useOutbox()
  const date = useShortDate()
  const { me } = useSession()
  const { current } = useSite()
  const projectId = current?.project.id ?? ''
  const siteId = current?.site.id
  const options = useQuery({ ...qualityOptionsQuery(projectId), enabled: !!projectId })
  const places = options.data?.places.filter((p) => !p.site_id || p.site_id === siteId) ?? []
  const [title, setTitle] = React.useState('')
  const [grade, setGrade] = React.useState('')
  const [back, setBack] = React.useState(0)
  const [place, setPlace] = React.useState<string | null>(null)
  const key = React.useRef(newKey())
  const day = (n: number) => {
    const d = new Date(`${todayFor(me)}T12:00:00Z`)
    d.setUTCDate(d.getUTCDate() - n)
    return d.toISOString().slice(0, 10)
  }
  const save = () =>
    outbox.saveRecord({
      method: 'POST',
      path: '/quality/cubes',
      key: key.current,
      body: { project_id: projectId, site_id: siteId, place_id: place, title: title.trim(), grade: Number(grade), cast_on: day(back) },
      title: `${q.cubes}: ${title.trim()} M${grade}`,
      place: current ? `${current.project.name} · ${current.site.name}` : '',
    })
  return (
    <Screen>
      <BackHeader cat="material" title={q.addCube} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <Field label={q.poured}>
            <Input accessibilityLabel={q.poured} value={title} onChangeText={setTitle} placeholder={q.pouredHint} maxLength={120} />
          </Field>
          <Field label={q.grade}>
            <View style={styles.wrap}>
              {GRADES.map((g) => <Chip key={g} label={`M${g}`} selected={grade === String(g)} onPress={() => setGrade(String(g))} />)}
            </View>
            <Input accessibilityLabel={q.otherGrade} value={GRADES.includes(Number(grade)) ? '' : grade} onChangeText={(v) => setGrade(v.replace(/\D/g, '').slice(0, 3))} placeholder={q.otherGrade} keyboardType="number-pad" />
          </Field>
          <Field label={q.castOn}>
            <View style={styles.wrap}>
              {DAYS.map((n) => <Chip key={n} label={n === 0 ? t.give.dues.today : date(day(n))} selected={back === n} onPress={() => setBack(n)} />)}
            </View>
          </Field>
          {places.length ? (
            <Field label={q.where}>
              <PlaceChips places={places} value={place} onChange={setPlace} />
            </Field>
          ) : null}
          <Text style={font.small}>{q.willRemind}</Text>
        </ScrollView>
        <SaveBar save={save} check={() => (!title.trim() ? q.sayPoured : !(Number(grade) >= 5 && Number(grade) <= 100) ? q.sayGrade : null)} />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl }, wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm } })
