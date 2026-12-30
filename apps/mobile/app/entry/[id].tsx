import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { amount, words } from '../../src/lib/day'
import { fetchSiteDay } from '../../src/lib/mesiri'
import { kept } from '../../src/lib/kept'
import { todayFor, useSession, useSite } from '../../src/lib/session'
import { correctWork, mayReverseStock, takeBack, workEntryQuery } from '../../src/lib/entries'
import { Decision } from '../../src/components/Decision'
import { Field, Input, SaveBar, Stepper } from '../../src/components/FormBits'
import { BackHeader, Button, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-35: one thing told today, opened from its row: put the work, amount or note right, or take the entry back.
// Work is corrected; a delivery or a use is taken back and told again (stock is moved back, never edited).

const STALE = ['site-day', 'work-entry', 'schedule', 'stock', 'office']

export default function EntryPage() {
  const { t } = useWords()
  const e = t.entry
  const client = useQueryClient()
  const { id } = useLocalSearchParams<{ id: string }>()
  const { me } = useSession()
  const { current } = useSite()
  const date = todayFor(me)
  const siteId = current?.site.id
  const day = useQuery({ queryKey: ['site-day', siteId, date], queryFn: kept(`site-day:${siteId}:${date}`, () => fetchSiteDay(siteId as string, date)), enabled: !!siteId })
  const found = day.data?.items.find((i) => i.id === id)
  const [item, setItem] = React.useState(found)
  React.useEffect(() => {
    if (found) setItem(found)
  }, [found])
  const isWork = item?.fact_type === 'activity'
  const draft = item?.review === 'draft'
  const work = useQuery({ ...workEntryQuery(id), enabled: isWork })
  const own = work.data?.quantities.length === 1 ? work.data.quantities[0] : null
  const [form, setForm] = React.useState<{ what: string; qty: string; note: string } | null>(null)

  const save = async () => {
    const w = work.data!
    const f = form!
    await correctWork(id, {
      ...(f.what.trim() !== (w.work_type ?? '') ? { work_type: f.what.trim() } : {}),
      ...(f.note.trim() !== (w.narrative ?? '') ? { narrative: f.note.trim() || null } : {}),
      ...(own && Number(f.qty) !== Number(own.quantity) ? { quantity: f.qty } : {}),
    })
    for (const k of STALE) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }

  const mayTake = !!item && (draft || isWork || mayReverseStock(me?.role))
  return (
    <Screen>
      <BackHeader cat={item?.section === 'materials' ? 'material' : 'work'} title={item ? words(item.title) : e.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {day.isLoading || (isWork && work.isLoading) ? <Loading label={t.loading} /> : null}
          {!item && !day.isLoading ? <Notice tone="info" text={day.isError ? t.couldNotLoad : e.gone} /> : null}
          {isWork && work.isError ? <Notice text={t.couldNotLoad} /> : null}
          {form ? (
            <>
              <Field label={e.what}>
                <Input accessibilityLabel={e.what} value={form.what} onChangeText={(what) => setForm({ ...form, what })} maxLength={200} />
              </Field>
              {own ? (
                <Field label={e.howMuch}>
                  <Stepper label={e.howMuch} value={form.qty} onChange={(qty) => setForm({ ...form, qty })} unit={own.unit ?? undefined} />
                </Field>
              ) : null}
              <Field label={t.note}>
                <Input accessibilityLabel={t.note} value={form.note} onChangeText={(note) => setForm({ ...form, note })} multiline maxLength={2000} />
              </Field>
            </>
          ) : item ? (
            <>
              {isWork && own ? <Text style={font.title}>{amount(own.quantity)} {own.unit}</Text> : null}
              {item.detail ? <Text style={isWork ? font.body : font.title}>{item.detail}</Text> : null}
              {draft ? <Label>{t.draftMark}</Label> : null}
              {isWork && work.data ? (
                <Button kind="secondary" label={t.correctIt} onPress={() => setForm({ what: work.data.work_type ?? '', qty: own ? amount(own.quantity) : '', note: work.data.narrative ?? '' })} />
              ) : null}
              {!isWork ? <Text style={font.small}>{mayTake ? e.thenAgain : e.askOffice}</Text> : null}
            </>
          ) : null}
        </ScrollView>
        {form ? (
          <SaveBar save={save} check={() => (form.what.trim().length < 2 ? e.sayWhat : own && !(Number(form.qty) > 0) ? e.sayHowMuch : null)} />
        ) : (
          <Decision
            choices={mayTake && found ? [{ id: 'back', label: e.takeBack, kind: 'secondary', words: { ask: e.why, need: true, ready: e.reasons }, run: (why) => takeBack(item.fact_type, id, draft, why) }] : []}
            stale={STALE.filter((k) => k !== 'work-entry')}
            back="/"
          />
        )}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg } })
