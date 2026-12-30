import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { base64Of } from '../src/lib/api'
import { isOffice, num, show, suppliersQuery } from '../src/lib/approvals'
import { newKey } from '../src/lib/mesiri'
import { REASONS, RETURN_STALE, sendBack, sourcesQuery, type ReturnReason } from '../src/lib/returns'
import { useSession, useSite } from '../src/lib/session'
import { useShortDate } from '../src/components/WorkRows'
import { Field, Input, SaveBar, Stepper } from '../src/components/FormBits'
import { OnePhoto } from '../src/components/QualityRows'
import { BackHeader, Card, Chip, Label, Loading, Notice, Screen } from '../src/components/ui'
import { font, space } from '../src/theme'

// MOB-41: send material back: the supplier, how much of which delivery, and why. Sent live, never queued: it lowers
// stock and what is owed to the supplier.

export default function ReturnNew() {
  const { t } = useWords()
  const b = t.returns
  const client = useQueryClient()
  const date = useShortDate()
  const { me } = useSession()
  const { current } = useSite()
  const siteId = current?.site.id ?? ''
  const office = isOffice(me?.role)
  const vendors = useQuery({ ...suppliersQuery, enabled: !!me && office })
  const [who, setWho] = React.useState('')
  const [vendor, setVendor] = React.useState<{ id: string; name: string } | null>(null)
  const sources = useQuery({ ...sourcesQuery(vendor?.id ?? '', siteId), enabled: !!vendor && !!siteId })
  const [amounts, setAmounts] = React.useState<Record<string, string>>({})
  const [reason, setReason] = React.useState<ReturnReason | null>(null)
  const [note, setNote] = React.useState('')
  const [photo, setPhoto] = React.useState<string | null>(null)
  const typed = who.trim().toLowerCase()
  const known = (vendors.data ?? []).filter((v) => !typed || v.name.toLowerCase().includes(typed)).slice(0, 8)
  const lines = (sources.data ?? []).filter((s) => num(amounts[s.receipt_id]) > 0)

  // The same entry sent again (a reply that never came) is one return.
  const entry = JSON.stringify([vendor?.id, amounts, reason, note, photo])
  const key = React.useRef({ entry, key: newKey() })
  if (key.current.entry !== entry) key.current = { entry, key: newKey() }

  const save = async () => {
    await sendBack(key.current.key, {
      vendor_id: vendor!.id,
      project_id: current!.project.id,
      site_id: siteId,
      notes: note.trim() || null,
      lines: lines.map((s) => ({ receipt_id: s.receipt_id, quantity: amounts[s.receipt_id], reason: reason! })),
      photos: photo ? [{ content_type: 'image/jpeg', data_base64: await base64Of(photo) }] : [],
    })
    for (const k of RETURN_STALE) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () => {
    if (!vendor) return b.sayWho
    if (!lines.length) return b.sayHow
    const over = lines.find((s) => num(amounts[s.receipt_id]) > num(s.left))
    if (over) return b.tooMuch(`${show(over.left)} ${over.unit} ${over.material}`)
    return reason ? null : b.sayWhy
  }

  return (
    <Screen>
      <BackHeader cat="material" title={b.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {!office ? <Notice tone="info" text={b.officeOnly} /> : null}
          {office ? (
            <Field label={b.who}>
              {vendor ? (
                <View style={styles.wrap}>
                  <Chip
                    label={vendor.name}
                    selected
                    onPress={() => {
                      setVendor(null)
                      setAmounts({})
                    }}
                  />
                </View>
              ) : (
                <>
                  <Input accessibilityLabel={b.who} value={who} onChangeText={setWho} maxLength={120} />
                  <View style={styles.wrap}>
                    {known.map((v) => (
                      <Chip key={v.id} label={v.name} onPress={() => setVendor(v)} />
                    ))}
                  </View>
                </>
              )}
            </Field>
          ) : null}
          {vendors.isError ? <Notice text={t.couldNotLoad} /> : null}
          {vendor && sources.isLoading ? <Loading label={t.loading} /> : null}
          {vendor && sources.isError ? <Notice text={t.couldNotLoad} /> : null}
          {vendor && sources.isSuccess && !sources.data.length ? <Notice tone="info" text={b.nothing} /> : null}
          {vendor && sources.data?.length ? (
            <>
              <Field label={b.howMuch}>
                {sources.data.map((s) => (
                  <Card key={s.receipt_id} style={styles.line}>
                    <View style={{ gap: 2 }}>
                      <Text style={font.heading}>{s.material}</Text>
                      <Label>{b.came(date(s.date), `${show(s.left)} ${s.unit}`)}</Label>
                    </View>
                    <Stepper label={`${s.material}, ${date(s.date)}`} value={amounts[s.receipt_id] ?? ''} onChange={(v) => setAmounts((x) => ({ ...x, [s.receipt_id]: v }))} unit={s.unit} max={num(s.left)} />
                  </Card>
                ))}
              </Field>
              <Field label={b.why}>
                <View style={styles.wrap}>
                  {REASONS.map((x) => (
                    <Chip key={x} label={b.reasons[x]} selected={reason === x} onPress={() => setReason(x)} />
                  ))}
                </View>
              </Field>
              <OnePhoto label={t.takePhoto} value={photo} onChange={setPhoto} />
              <Field label={t.note}>
                <Input accessibilityLabel={t.note} value={note} onChangeText={setNote} maxLength={500} />
              </Field>
            </>
          ) : null}
        </ScrollView>
        {vendor && sources.data?.length ? <SaveBar label={b.go} save={save} check={check} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  line: { padding: 14, gap: space.md },
})
