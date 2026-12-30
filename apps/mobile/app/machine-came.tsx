import * as React from 'react'
import { ScrollView, StyleSheet, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { fleetQuery, hireBack, moveMachine } from '../src/lib/site-ops'
import { useSession, useSite } from '../src/lib/session'
import { Decision } from '../src/components/Decision'
import { Field } from '../src/components/FormBits'
import { BackHeader, Button, Chip, Label, Loading, Notice, Screen } from '../src/components/ui'
import { space } from '../src/theme'

// MOB-43: a machine came to this site: from another site, or back on hire; or a new one (MOB-50).

export default function MachineCame() {
  const { t } = useWords()
  const m = t.machines
  const router = useRouter()
  const { me } = useSession()
  const { current } = useSite()
  const fleet = useQuery({ ...fleetQuery, enabled: !!me })
  const siteId = current?.site.id
  const away = (fleet.data ?? []).filter((x) => x.site_id !== siteId)
  const [id, setId] = React.useState<string | null>(null)
  const it = away.find((x) => x.id === id)
  return (
    <Screen>
      <BackHeader cat="machine" title={m.came} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <ScrollView contentContainerStyle={styles.body}>
        {fleet.isLoading ? <Loading label={t.loading} /> : null}
        {fleet.isError ? <Notice text={t.couldNotLoad} /> : null}
        {fleet.isSuccess && !away.length ? <Notice tone="info" text={m.allHere} /> : null}
        {away.length ? (
          <Field label={m.which}>
            <View style={styles.wrap}>
              {away.map((x) => (
                <Chip key={x.id} label={x.name} selected={id === x.id} onPress={() => setId(id === x.id ? null : x.id)} />
              ))}
            </View>
          </Field>
        ) : null}
        {it ? <Label>{it.status === 'off_hire' ? m.offHire : it.site_name ? m.nowAt(it.site_name) : m.nowhere}</Label> : null}
        {siteId ? <Button label={m.newOne} kind="secondary" onPress={() => router.push('/machine-new')} /> : null}
      </ScrollView>
      <Decision choices={it && siteId ? [{ id: 'came', label: m.itCame, kind: 'accent', run: () => (it.status === 'off_hire' ? hireBack(it.id, siteId) : moveMachine(it.id, siteId)) }] : []} stale={['machines']} back="/machines" />
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
