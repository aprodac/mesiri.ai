import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { fetchRequest, num, show, suppliersQuery } from '../src/lib/approvals'
import { newKey } from '../src/lib/mesiri'
import { askForQuotes } from '../src/lib/quotes'
import { todayFor, useSession } from '../src/lib/session'
import { dayAfter } from '../src/components/AskParts'
import { Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Button, Card, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-59: ask suppliers for prices on a site's request: what is still to buy, at its site. Nothing is sent to anybody
// from here; the next page has the WhatsApp message for each supplier.

const BY = [1, 2, 3, 7] as const

export default function QuoteAsk() {
  const { t } = useWords()
  const q = t.quotes
  const router = useRouter()
  const client = useQueryClient()
  const { request: id } = useLocalSearchParams<{ request: string }>()
  const { me } = useSession()
  const asked = useQuery({ queryKey: ['approval', 'material_request', id], queryFn: () => fetchRequest(id), enabled: !!me })
  const vendors = useQuery({ ...suppliersQuery, enabled: !!me })
  const r = asked.data
  const [picked, setPicked] = React.useState<string[]>([])
  const [typed, setTyped] = React.useState('')
  const [by, setBy] = React.useState<(typeof BY)[number]>(2)

  const find = typed.trim().toLowerCase()
  const all = vendors.data ?? []
  const known = (name: string) => all.find((v) => v.name.trim().toLowerCase() === name.toLowerCase())
  const shown = all.filter((v) => !picked.includes(v.name) && (!find || v.name.toLowerCase().includes(find))).slice(0, 8)
  const add = (name: string) => {
    if (!picked.some((x) => x.toLowerCase() === name.toLowerCase())) setPicked([...picked, name])
    setTyped('')
  }

  const entry = JSON.stringify([picked, by])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) key.current = { entry, key: newKey() }
  const made = React.useRef('')
  const save = async () => {
    const body = { request_id: id, vendor_ids: picked.flatMap((n) => known(n)?.id ?? []), suppliers: picked.filter((n) => !known(n)), due_date: dayAfter(todayFor(me), by) }
    made.current = (await askForQuotes(key.current.key, body)).id
    for (const k of ['quotes', 'suppliers']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }

  return (
    <Screen>
      <BackHeader cat="material" title={q.ask} subtitle={r ? [r.ref, r.site_name].join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {asked.isLoading ? <Loading label={t.loading} /> : null}
          {asked.isError ? <Notice text={asked.error instanceof ApiError ? asked.error.message : t.couldNotLoad} /> : null}
          {r ? (
            <>
              <Card>
                {r.lines.map((l, i) => (
                  <View key={l.id} style={[styles.row, i > 0 && styles.line]}>
                    <Text style={[font.strong, { flex: 1 }]}>{l.material}</Text>
                    <Text style={font.figure}>{`${show(num(l.to_buy) > 0 ? l.to_buy : l.quantity)} ${l.unit_name || l.unit}`}</Text>
                  </View>
                ))}
              </Card>
              <Field label={q.whom}>
                {picked.length ? (
                  <View style={styles.wrap}>
                    {picked.map((n) => (
                      <Chip key={n} label={n} selected onPress={() => setPicked(picked.filter((x) => x !== n))} />
                    ))}
                  </View>
                ) : null}
                <Input accessibilityLabel={q.whom} placeholder={q.nameHint} value={typed} onChangeText={setTyped} maxLength={120} />
                <View style={styles.wrap}>
                  {shown.map((v) => (
                    <Chip key={v.id} label={`+ ${v.name}`} onPress={() => add(v.name)} />
                  ))}
                </View>
                {find.length > 1 && !known(typed.trim()) ? <Button small kind="secondary" label={q.addNew(typed.trim())} onPress={() => add(typed.trim())} style={{ alignSelf: 'flex-start' }} /> : null}
              </Field>
              <Field label={q.replyBy}>
                <View style={styles.wrap}>
                  {BY.map((d) => (
                    <Chip key={d} label={q.by[d]} selected={by === d} onPress={() => setBy(d)} />
                  ))}
                </View>
              </Field>
              <Text style={font.small}>{q.notSentYet}</Text>
            </>
          ) : null}
        </ScrollView>
        {r ? <SaveBar label={q.next} save={save} check={() => (picked.length ? null : q.sayWhom)} onSaved={() => router.replace({ pathname: '/quote/[id]', params: { id: made.current } })} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, paddingHorizontal: 14, paddingVertical: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
