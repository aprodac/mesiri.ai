import * as React from 'react'
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { useSite } from '../../src/lib/session'
import { checksQuery, cubesQuery, qualityOptionsQuery } from '../../src/lib/quality'
import { CheckRow, CubeRow } from '../../src/components/QualityRows'
import { BackHeader, Button, Card, Loading, Notice, Screen, SectionHead } from '../../src/components/ui'
import { colors, space } from '../../src/theme'

// MOB-36: this site's checks and cube tests: what needs someone first, what has passed last.

const PASSED_SHOWN = 10

export default function Quality() {
  const { t } = useWords()
  const q = t.quality
  const router = useRouter()
  const { current } = useSite()
  const projectId = current?.project.id ?? ''
  const siteId = current?.site.id ?? ''
  const checks = useQuery({ ...checksQuery(projectId, siteId), enabled: !!siteId })
  const cubes = useQuery({ ...cubesQuery(projectId, siteId), enabled: !!siteId })
  const options = useQuery({ ...qualityOptionsQuery(projectId), enabled: !!projectId })
  const all = [checks, cubes]
  const open = checks.data?.filter((c) => c.state !== 'passed') ?? []
  const passed = checks.data?.filter((c) => c.state === 'passed').slice(0, PASSED_SHOWN) ?? []
  const waits = (s: string) => (s === 'due' ? 0 : s === 'low' || s === 'early_low' ? 1 : s === 'waiting' ? 2 : 3)
  const sets = [...(cubes.data ?? [])].sort((a, b) => waits(a.state) - waits(b.state))
  const failed = all.find((x) => x.isError)?.error
  return (
    <Screen>
      <BackHeader cat="work" title={q.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={all.some((x) => x.isRefetching)} onRefresh={() => void Promise.all(all.map((x) => x.refetch()))} />}>
        {options.data?.may_write ? (
          <>
            <Button kind="accent" label={q.start} icon={<Plus size={20} color={colors.onBrand} strokeWidth={2.4} />} onPress={() => router.push('/quality/start')} />
            <Button kind="secondary" label={q.addCube} onPress={() => router.push('/quality/cube/new')} />
          </>
        ) : null}
        {all.some((x) => x.isLoading) ? <Loading label={t.loading} /> : null}
        {failed ? <Notice text={failed instanceof ApiError ? failed.message : t.couldNotLoad} /> : null}
        {checks.data && !open.length ? <Notice tone="info" text={q.noChecks} /> : null}
        {open.length ? (
          <View style={styles.part}>
            <SectionHead label={q.openChecks} count={open.length} />
            <Card>{open.map((c, i) => <CheckRow key={c.id} check={c} first={i === 0} />)}</Card>
          </View>
        ) : null}
        {sets.length ? (
          <View style={styles.part}>
            <SectionHead label={q.cubes} count={sets.length} />
            <Card>{sets.map((c, i) => <CubeRow key={c.id} cube={c} first={i === 0} />)}</Card>
          </View>
        ) : null}
        {passed.length ? (
          <View style={styles.part}>
            <SectionHead label={q.passed} />
            <Card>{passed.map((c, i) => <CheckRow key={c.id} check={c} first={i === 0} />)}</Card>
          </View>
        ) : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg }, part: { gap: space.sm } })
