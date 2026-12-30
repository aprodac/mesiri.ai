import * as React from 'react'
import { ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { num, show } from '../../src/lib/approvals'
import { fleetQuery, moveMachine, offHire, serviced } from '../../src/lib/site-ops'
import { useShortDate } from '../../src/components/WorkRows'
import { useSession, useSite } from '../../src/lib/session'
import { Decision, type Choice } from '../../src/components/Decision'
import { Field } from '../../src/components/FormBits'
import { BackHeader, Chip, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-43: one machine: it went to another site, went back to the hire company (the rent stops), or was serviced.
// Live, never queued: it moves the hire.

export default function MachinePage() {
  const { t } = useWords()
  const m = t.machines
  const { me } = useSession()
  const { places } = useSite()
  const date = useShortDate()
  const { id } = useLocalSearchParams<{ id: string }>()
  const fleet = useQuery({ ...fleetQuery, enabled: !!me })
  const it = fleet.data?.find((x) => x.id === id)
  const [to, setTo] = React.useState<string | null>(null)
  const others = places.filter((p) => p.site.id !== it?.site_id)
  const hired = it?.ownership === 'hired'
  const active = it?.status === 'active'
  const choices: Choice[] = !it
    ? []
    : to
      ? [{ id: 'move', label: m.moveIt, kind: 'accent', run: () => moveMachine(id, to) }]
      : active
        ? [
            { id: 'off', label: hired ? m.sentBack : m.standDown, kind: 'secondary', words: { ask: hired ? m.sentBackAsk : m.standDownAsk, need: false, ready: [] }, run: (note) => offHire(id, note) },
            { id: 'service', label: m.serviced, kind: 'secondary', words: { ask: m.servicedAsk, need: false, ready: [] }, run: (note) => serviced(id, note) },
          ]
        : []
  return (
    <Screen>
      <BackHeader cat="machine" title={it?.name ?? m.title} subtitle={it ? [it.ref, it.site_name].filter(Boolean).join(' · ') : undefined} />
      <ScrollView contentContainerStyle={styles.body}>
        {fleet.isLoading ? <Loading label={t.loading} /> : null}
        {!it && !fleet.isLoading ? <Notice tone="info" text={fleet.isError ? t.couldNotLoad : m.none} /> : null}
        {it ? (
          <>
            <Text style={font.title}>{it.status === 'off_hire' ? m.isOff : it.site_name ? m.nowAt(it.site_name) : m.nowhere}</Text>
            {it.last_service_on ? <Label>{m.lastService(date(it.last_service_on))}</Label> : null}
            {it.operator_name ? <Label>{it.operator_name}</Label> : null}
            {it.service ? <Text style={it.service.status === 'ok' ? font.body : font.strong}>{num(it.service.left) > 0 ? m.serviceIn(show(it.service.left)) : m.serviceDue}</Text> : null}
            {others.length ? (
              <Field label={m.wentTo}>
                <View style={styles.wrap}>
                  {others.map((p) => (
                    <Chip key={p.site.id} label={`${p.project.name} · ${p.site.name}`} selected={to === p.site.id} onPress={() => setTo(to === p.site.id ? null : p.site.id)} />
                  ))}
                </View>
              </Field>
            ) : null}
          </>
        ) : null}
      </ScrollView>
      <Decision choices={choices} stale={['machines']} back="/machines" />
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
