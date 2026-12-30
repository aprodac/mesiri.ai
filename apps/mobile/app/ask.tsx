import * as React from 'react'
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { Mic, X } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { num } from '../src/lib/approvals'
import { newKey, type CatalogMaterial } from '../src/lib/mesiri'
import { useOutbox } from '../src/lib/outbox'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { ByWhen, dayAfter, MaterialPick, type Days } from '../src/components/AskParts'
import { Field, Input, SaveBar, Stepper } from '../src/components/FormBits'
import { BackHeader, Button, Card, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-44: ask for material without speaking: several items, by when, and what for. The dashboard's own request
// (POST /procurement/requests), through the outbox. Asked for or on order already: the server says so, and it is
// asked again only when the person says so.

export default function AskPage() {
  const { t } = useWords()
  const a = t.ask
  const router = useRouter()
  const outbox = useOutbox()
  const { me } = useSession()
  const { current } = useSite()
  const siteId = current?.site.id
  const [lines, setLines] = React.useState<{ material: CatalogMaterial; quantity: string }[]>([])
  const [days, setDays] = React.useState<Days>(null)
  const [why, setWhy] = React.useState('')
  const again = React.useRef(false)

  const entry = JSON.stringify([siteId, lines.map((l) => [l.material.id, l.quantity]), days, why])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) {
    key.current = { entry, key: newKey() }
    again.current = false
  }
  const save = () => {
    return outbox.saveRecord({
      method: 'POST',
      path: '/procurement/requests',
      key: key.current.key,
      body: {
        project_id: current?.project.id,
        site_id: siteId,
        needed_by: days === null ? null : dayAfter(todayFor(me), days),
        purpose: why.trim() || null,
        confirm_duplicate: again.current,
        lines: lines.map((l) => ({ material_id: l.material.id, unit_id: l.material.default_unit_id, quantity: l.quantity })),
      },
      title: `${t.askForMaterial}: ${lines.map((l) => `${l.quantity} ${l.material.default_unit ?? ''} ${l.material.name}`).join(', ')}`,
      place: current ? `${current.project.name} · ${current.site.name}` : '',
    })
  }
  const check = () => (!lines.length ? a.sayWhat : lines.some((l) => !(num(l.quantity) > 0)) ? a.sayHow : null)

  return (
    <Screen>
      <BackHeader cat="material" title={t.askForMaterial} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <Button small kind="secondary" label={a.speak} icon={<Mic size={18} color={colors.ink} strokeWidth={2} />} onPress={() => router.replace('/speak')} style={{ alignSelf: 'flex-start' }} />
          {lines.map((l) => (
            <Card key={l.material.id} style={styles.line}>
              <View style={styles.top}>
                <Text style={[font.heading, { flex: 1 }]}>{l.material.name}</Text>
                <Pressable accessibilityRole="button" accessibilityLabel={a.takeOff(l.material.name)} hitSlop={12} onPress={() => setLines((x) => x.filter((y) => y !== l))}>
                  <X size={20} color={colors.muted} />
                </Pressable>
              </View>
              <Stepper label={l.material.name} value={l.quantity} onChange={(quantity) => setLines((x) => x.map((y) => (y === l ? { ...y, quantity } : y)))} unit={l.material.default_unit ?? undefined} />
            </Card>
          ))}
          <MaterialPick label={lines.length ? a.more : a.what} projectId={current?.project.id} siteId={siteId} taken={lines.map((l) => l.material.id)} onPick={(material) => setLines((x) => [...x, { material, quantity: '' }])} />
          <ByWhen days={days} onChange={setDays} />
          <Field label={a.why}>
            <Input accessibilityLabel={a.why} value={why} onChangeText={setWhy} maxLength={300} />
          </Field>
        </ScrollView>
        <SaveBar
          label={a.go}
          save={save}
          check={check}
          extra={(e, retry) =>
            e instanceof ApiError && e.code === 'possible_duplicate' ? (
              <Button
                kind="secondary"
                label={a.anyway}
                onPress={() => {
                  again.current = true
                  retry()
                }}
              />
            ) : null
          }
        />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  line: { padding: 14, gap: space.md },
  top: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
})
