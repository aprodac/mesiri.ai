import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { newKey } from '../../src/lib/mesiri'
import { useSite } from '../../src/lib/session'
import { qualityOptionsQuery, startCheck } from '../../src/lib/quality'
import { PlaceChips } from '../../src/components/QualityRows'
import { Field, Input, SaveBar } from '../../src/components/FormBits'
import { BackHeader, Chip, Loading, Notice, Screen } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-36: start a check: a ready list or one's own points, and where. It opens at once, so it needs signal.

const OWN = 'own'

export default function StartCheck() {
  const { t } = useWords()
  const q = t.quality
  const router = useRouter()
  const client = useQueryClient()
  const { current } = useSite()
  const projectId = current?.project.id ?? ''
  const siteId = current?.site.id
  const options = useQuery({ ...qualityOptionsQuery(projectId), enabled: !!projectId })
  const [list, setList] = React.useState<string | null>(null)
  const [title, setTitle] = React.useState('')
  const [place, setPlace] = React.useState<string | null>(null)
  const [extra, setExtra] = React.useState('')
  const key = React.useRef(newKey())
  const made = React.useRef<string | null>(null)
  const chosen = options.data?.checklists.find((c) => c.key === list)
  const places = options.data?.places.filter((p) => !p.site_id || p.site_id === siteId) ?? []
  const own = extra.split('\n').map((s) => s.trim()).filter(Boolean)
  const save = async () => {
    const check = await startCheck({ project_id: projectId, site_id: siteId, place_id: place, checklist: list, title: title.trim() || null, points: own }, key.current)
    made.current = check.id
    void client.invalidateQueries({ queryKey: ['quality'] })
    return { status: 'answered' as const, answer: null }
  }
  return (
    <Screen>
      <BackHeader cat="work" title={q.start} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {options.isLoading ? <Loading label={t.loading} /> : null}
          {options.isError ? <Notice text={t.couldNotLoad} /> : null}
          <Field label={q.which}>
            <View style={styles.wrap}>
              {options.data?.checklists.map((c) => <Chip key={c.key} label={c.title} selected={list === c.key} onPress={() => setList(c.key)} />)}
              {options.data ? <Chip label={q.own} selected={list === OWN} onPress={() => setList(OWN)} /> : null}
            </View>
          </Field>
          {chosen ? <Text style={font.small}>{chosen.points.map((p) => `• ${p}`).join('\n')}</Text> : null}
          <Field label={list === OWN ? q.name : q.nameOptional}>
            <Input accessibilityLabel={q.name} value={title} onChangeText={setTitle} placeholder={chosen?.title ?? q.nameHint} maxLength={120} />
          </Field>
          {places.length ? (
            <Field label={q.where}>
              <PlaceChips places={places} value={place} onChange={setPlace} />
            </Field>
          ) : null}
          <Field label={q.ownPoints}>
            <Input accessibilityLabel={q.ownPoints} value={extra} onChangeText={setExtra} placeholder={q.onePerLine} multiline />
          </Field>
        </ScrollView>
        <SaveBar label={q.start} save={save} check={() => (!list ? q.pickList : list === OWN && (!own.length || !title.trim()) ? q.ownNeeds : null)} onSaved={() => router.replace({ pathname: '/quality/[id]', params: { id: made.current as string } })} />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl }, wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm } })
