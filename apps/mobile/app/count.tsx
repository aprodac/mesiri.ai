import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { newKey } from '../src/lib/mesiri'
import { amount } from '../src/lib/day'
import { useOutbox } from '../src/lib/outbox'
import { approveCount, COUNT_REASONS, countQuery, openCountQuery, startCount, type CountReason } from '../src/lib/site-ops'
import { useSite } from '../src/lib/session'
import { Decision } from '../src/components/Decision'
import { SaveBar, Stepper } from '../src/components/FormBits'
import { BackHeader, Button, Card, Chip, Label, Loading, Notice, Screen, SectionHead } from '../src/components/ui'
import { font, space } from '../src/theme'

// MOB-20: counting the stock at a site (the dashboard's own stock count): start, count each material, say why it
// differs. The office approves; until then nothing moves. With ?id it is that count, opened from Approvals.

export default function CountPage() {
  const { t } = useWords()
  const c = t.count
  const outbox = useOutbox()
  const client = useQueryClient()
  const { current } = useSite()
  const { id } = useLocalSearchParams<{ id?: string }>()
  const siteId = current?.site.id ?? ''
  const mine = useQuery({ ...openCountQuery(siteId), enabled: !id && !!siteId })
  const one = useQuery({ ...countQuery(id ?? ''), enabled: !!id })
  const read = id ? one : mine
  const count = read.data ?? null

  const start = useMutation({
    mutationFn: (scope: 'top' | 'all') => startCount(siteId, scope),
    onSettled: () => client.invalidateQueries({ queryKey: ['stock-count'] }),
  })

  const [said, setSaid] = React.useState<Record<string, { counted: string; reason: CountReason | null }>>({})
  const lineOf = (l: { material_id: string; counted: string | null; reason: CountReason | null }) =>
    said[l.material_id] ?? { counted: l.counted === null ? '' : amount(l.counted), reason: l.reason }
  const changed = (count?.lines ?? []).filter((l) => said[l.material_id] && lineOf(l).counted !== '')
  const key = React.useRef(newKey())
  const save = () =>
    outbox.saveRecord({
      method: 'PUT',
      path: `/materials/stock-counts/${count?.id}/lines`,
      key: key.current,
      body: { lines: changed.map((l) => ({ material_id: l.material_id, counted: Number(lineOf(l).counted) || 0, reason: Number(lineOf(l).counted) === Number(l.book) ? null : lineOf(l).reason })) },
      title: `${c.title} ${count?.ref ?? ''}: ${c.nCounted(changed.length)}`,
      place: count ? `${count.project_name} · ${count.site_name}` : '',
    })
  const check = () => {
    if (!changed.length) return c.sayCount
    const why = changed.find((l) => Number(lineOf(l).counted) !== Number(l.book) && !lineOf(l).reason)
    return why ? c.sayWhy(why.material) : null
  }

  return (
    <Screen>
      <BackHeader cat="material" title={c.title} subtitle={count ? `${count.ref} · ${count.site_name}` : current?.site.name} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {read.isLoading ? <Loading label={t.loading} /> : null}
          {read.isError ? <Notice text={read.error instanceof ApiError ? read.error.message : t.couldNotLoad} /> : null}
          {read.isSuccess && !count ? (
            <>
              <Text style={font.body}>{c.lead}</Text>
              <Button kind="accent" label={c.startTop} busy={start.isPending && start.variables === 'top'} disabled={start.isPending} onPress={() => start.mutate('top')} />
              <Button kind="secondary" label={c.startAll} busy={start.isPending && start.variables === 'all'} disabled={start.isPending} onPress={() => start.mutate('all')} />
              {start.isError ? <Notice text={start.error instanceof ApiError ? start.error.message : String(start.error)} /> : null}
            </>
          ) : null}
          {count ? (
            <>
              <Text style={font.small}>{count.status === 'open' ? c.how : c.closed}</Text>
              <SectionHead label={c.nCounted(count.counts.counted)} right={<Label>{`/ ${count.counts.lines}`}</Label>} />
              {count.lines.map((l) => {
                const mineLine = lineOf(l)
                const differs = mineLine.counted !== '' && Number(mineLine.counted) !== Number(l.book)
                const set = (v: Partial<typeof mineLine>) => setSaid((x) => ({ ...x, [l.material_id]: { ...mineLine, ...v } }))
                return (
                  <Card key={l.material_id} style={styles.line}>
                    <View style={styles.top}>
                      <Text style={[font.heading, { flex: 1 }]}>{l.material}</Text>
                      <Label>{c.book(`${amount(l.book)} ${l.unit}`)}</Label>
                    </View>
                    {count.status === 'open' ? (
                      <>
                        <Stepper label={l.material} value={mineLine.counted} onChange={(counted) => set({ counted })} unit={l.unit} />
                        {mineLine.counted === '' ? <Button small kind="text" label={c.same} onPress={() => set({ counted: amount(l.book), reason: null })} style={{ alignSelf: 'flex-start' }} /> : null}
                      </>
                    ) : (
                      <Text style={font.figure}>{l.counted === null ? c.notCounted : `${amount(l.counted)} ${l.unit}`}</Text>
                    )}
                    {differs ? (
                      <View style={{ gap: space.sm }}>
                        <Label tone="ink">{c.why(`${Number(mineLine.counted) > Number(l.book) ? '+' : '−'}${amount(Math.abs(Number(mineLine.counted) - Number(l.book)))} ${l.unit}`)}</Label>
                        <View style={styles.wrap}>
                          {COUNT_REASONS.map((r) => (
                            <Chip key={r} label={c.reasons[r]} selected={mineLine.reason === r} onPress={() => set({ reason: r })} />
                          ))}
                        </View>
                      </View>
                    ) : null}
                  </Card>
                )
              })}
            </>
          ) : null}
        </ScrollView>
        {count?.status === 'open' && changed.length ? (
          <SaveBar
            label={c.save(changed.length)}
            save={save}
            check={check}
            onSaved={() => {
              key.current = newKey()
              setSaid({})
              void read.refetch()
            }}
            key={count.counts.counted}
          />
        ) : null}
        {count?.may_approve && !changed.length ? (
          <Decision stale={['stock-count', 'stock', 'approvals']} back="/approvals" choices={[{ id: 'approve', label: t.approve, kind: 'accent', run: () => approveCount(count.id) }]} />
        ) : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  line: { padding: space.md, gap: space.md },
  top: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
