import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { num, show } from '../src/lib/approvals'
import { kept } from '../src/lib/kept'
import { fetchMaterials, fetchStock, newKey } from '../src/lib/mesiri'
import { useOutbox } from '../src/lib/outbox'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { Field, Input, SaveBar, Stepper } from '../src/components/FormBits'
import { BackHeader, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { font, space } from '../src/theme'

// MOB-33: send material from this site to another of the person's sites: one record on both (POST /materials/transfers),
// through the outbox. More than the site holds is refused, here and by the server.

export default function MovePage() {
  const { t } = useWords()
  const m = t.move
  const outbox = useOutbox()
  const { me } = useSession()
  const { current, places } = useSite()
  const siteId = current?.site.id
  const stock = useQuery({ queryKey: ['stock', siteId], queryFn: kept(`stock:${siteId}`, () => fetchStock(current?.project.id as string, siteId as string)), enabled: !!siteId })
  const materials = useQuery({ queryKey: ['materials'], queryFn: kept('materials', fetchMaterials), enabled: !!me, staleTime: 10 * 60_000 })
  const [material, setMaterial] = React.useState<string | null>(null)
  const [to, setTo] = React.useState<string | null>(null)
  const [quantity, setQuantity] = React.useState('')
  const [note, setNote] = React.useState('')
  const key = React.useRef(newKey())
  const held = (stock.data ?? []).filter((r) => (r.site_id === siteId || r.site_id === null) && num(r.closing) > 0)
  const row = held.find((r) => r.material_id === material)
  const unitId = materials.data?.items.find((x) => x.id === material)?.default_unit_id
  const others = places.filter((p) => p.site.id !== siteId)
  const target = others.find((p) => p.site.id === to)

  const save = () =>
    outbox.saveRecord({
      method: 'POST',
      path: '/materials/transfers',
      key: key.current,
      body: { from_site_id: siteId, to_site_id: to, material_id: material, unit_id: unitId, quantity, occurred_date: todayFor(me), notes: note.trim() || null },
      title: `${m.title}: ${quantity} ${row?.unit ?? ''} ${row?.material_name ?? ''} → ${target?.site.name ?? ''}`,
      place: current ? `${current.project.name} · ${current.site.name}` : '',
    })
  const check = () =>
    !row ? m.sayWhat : !(num(quantity) > 0) ? m.sayHow : num(quantity) > num(row.closing) ? m.tooMuch(`${show(row.closing)} ${row.unit}`) : !to ? m.sayWhere : !unitId ? t.couldNotLoad : null

  return (
    <Screen>
      <BackHeader cat="material" title={m.title} subtitle={current ? m.from(current.site.name) : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {stock.isLoading ? <Loading label={t.loading} /> : null}
          {stock.isError ? <Notice text={t.couldNotLoad} /> : null}
          {stock.isSuccess && !held.length ? <Notice tone="info" text={t.noStock} /> : null}
          {current && !others.length ? <Notice tone="info" text={m.oneSite} /> : null}
          {held.length && others.length ? (
            <>
              <Field label={m.what}>
                <View style={styles.wrap}>
                  {held.map((r) => (
                    <Chip key={r.material_id} label={r.material_name} selected={material === r.material_id} onPress={() => setMaterial(r.material_id)} />
                  ))}
                </View>
              </Field>
              {row ? (
                <Field label={m.howMuch} right={<Text style={font.small}>{m.here(`${show(row.closing)} ${row.unit}`)}</Text>}>
                  <Stepper label={m.howMuch} value={quantity} onChange={setQuantity} unit={row.unit} max={num(row.closing)} />
                </Field>
              ) : null}
              <Field label={m.where}>
                <View style={styles.wrap}>
                  {others.map((p) => (
                    <Chip key={p.site.id} label={`${p.project.name} · ${p.site.name}`} selected={to === p.site.id} onPress={() => setTo(p.site.id)} />
                  ))}
                </View>
              </Field>
              <Field label={t.note}>
                <Input accessibilityLabel={t.note} value={note} onChangeText={setNote} maxLength={300} />
              </Field>
            </>
          ) : null}
        </ScrollView>
        {held.length && others.length ? <SaveBar save={save} check={check} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
