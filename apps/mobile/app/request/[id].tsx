import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { amount } from '../../src/lib/day'
import { bringBackRequest, changeRequest, requestQuery, takeBackRequest, type CatalogMaterial } from '../../src/lib/mesiri'
import { todayFor, useSession } from '../../src/lib/session'
import { useShortDate } from '../../src/components/WorkRows'
import { Decision, type Choice } from '../../src/components/Decision'
import { ByWhen, dayAfter, MaterialPick, type Days } from '../../src/components/AskParts'
import { SaveBar, Stepper } from '../../src/components/FormBits'
import { BackHeader, Button, Card, Label, Loading, Notice, Screen, TimeChip } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-40: one request of the site: what was asked, the office's answer, and, while it waits, change the amounts,
// the date, add what was forgotten (MOB-47), or take it back (the dashboard's own PRC-31 routes). Live, never queued: the office may have ordered it since.

const STALE = ['requests', 'approvals', 'approval']

export default function RequestPage() {
  const { t } = useWords()
  const r = t.request
  const { me } = useSession()
  const client = useQueryClient()
  const date = useShortDate()
  const { id } = useLocalSearchParams<{ id: string }>()
  const read = useQuery({ ...requestQuery(id), enabled: !!me })
  const it = read.data
  const [edit, setEdit] = React.useState<Record<string, string> | null>(null)
  const kept = (it?.lines ?? []).map((l) => ({ id: l.id, material_id: l.material_id, unit_id: l.unit_id, quantity: edit?.[l.id] ?? l.quantity })).filter((l) => Number(l.quantity) > 0)
  const [added, setAdded] = React.useState<{ material: CatalogMaterial; quantity: string }[]>([])
  const [days, setDays] = React.useState<Days>(null)
  const extra = added.filter((x) => Number(x.quantity) > 0).map((x) => ({ material_id: x.material.id, unit_id: x.material.default_unit_id as string, quantity: x.quantity }))
  const save = async () => {
    await changeRequest(id, { lines: [...kept, ...extra], ...(days === null ? {} : { needed_by: dayAfter(todayFor(me), days) }) })
    for (const k of STALE) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const choices: Choice[] = [
    ...(it?.may_cancel ? [{ id: 'back', label: r.takeBack, kind: 'secondary' as const, run: () => takeBackRequest(id) }] : []),
    ...(it?.may_reopen ? [{ id: 'again', label: r.bringBack, kind: 'accent' as const, run: () => bringBackRequest(id) }] : []),
  ]
  const urgency = it?.status === 'rejected' ? 'overdue' : it?.status === 'ordered' || it?.status === 'sent' ? 'answered' : 'tomorrow'
  return (
    <Screen>
      <BackHeader cat="material" title={it?.ref ?? t.requests} subtitle={it ? `${it.project_name} · ${it.site_name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {read.isLoading ? <Loading label={t.loading} /> : null}
          {read.isError && !it ? <Notice text={read.error instanceof ApiError ? read.error.message : t.couldNotLoad} /> : null}
          {it ? (
            <>
              <View style={{ alignItems: 'flex-start', gap: space.sm }}>
                <TimeChip urgency={urgency} label={(t.status[it.status] ?? it.status).toUpperCase()} />
                {it.needed_by ? <Label>{t.neededBy(date(it.needed_by))}</Label> : null}
                {it.requested_by_name ? <Label>{r.askedBy(it.requested_by_name, date(it.created_at))}</Label> : null}
                {it.purpose ? <Text style={font.body}>{it.purpose}</Text> : null}
              </View>
              {it.decision_note ? <Notice tone={it.status === 'rejected' ? undefined : 'info'} text={it.decision_note} /> : null}
              <Card>
                {it.lines.map((l, i) => (
                  <View key={l.id} style={[styles.line, i > 0 && styles.next]}>
                    <Text style={font.heading}>{l.material}</Text>
                    {edit ? (
                      <Stepper label={l.material} value={edit[l.id]} onChange={(v) => setEdit({ ...edit, [l.id]: v })} unit={l.unit} />
                    ) : (
                      <Text style={font.body}>
                        {amount(l.quantity)} {l.unit_name || l.unit}
                      </Text>
                    )}
                  </View>
                ))}
                {edit
                  ? added.map((x) => (
                      <View key={x.material.id} style={[styles.line, styles.next]}>
                        <Text style={font.heading}>{x.material.name}</Text>
                        <Stepper label={x.material.name} value={x.quantity} onChange={(quantity) => setAdded(added.map((y) => (y === x ? { ...y, quantity } : y)))} unit={x.material.default_unit ?? undefined} />
                      </View>
                    ))
                  : null}
              </Card>
              {edit && it.lines.length > 1 ? <Text style={font.small}>{r.zeroOff}</Text> : null}
              {edit ? (
                <>
                  <MaterialPick label={t.ask.more} projectId={it.project_id} siteId={it.site_id} taken={[...it.lines.map((l) => l.material_id), ...added.map((x) => x.material.id)]} onPick={(material) => setAdded([...added, { material, quantity: '' }])} />
                  <ByWhen days={days} onChange={setDays} />
                </>
              ) : null}
              {it.orders.map((o) => (
                <Label key={o.id}>{[o.ref, o.vendor_name].filter(Boolean).join(' · ')}</Label>
              ))}
              {it.may_edit && !edit ? <Button kind="secondary" label={r.change} onPress={() => setEdit(Object.fromEntries(it.lines.map((l) => [l.id, amount(l.quantity)])))} /> : null}
            </>
          ) : null}
        </ScrollView>
        {edit ? <SaveBar save={save} check={() => (kept.length + extra.length ? null : r.sayHow)} /> : <Decision choices={choices} stale={STALE} back="/requests" />}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg },
  line: { padding: space.md, gap: space.sm },
  next: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
