import * as React from 'react'
import { StyleSheet, View } from 'react-native'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../lib/i18n'
import { kept } from '../lib/kept'
import { fetchMaterials, fetchStock, type CatalogMaterial } from '../lib/mesiri'
import { useSession } from '../lib/session'
import { Field, Input } from './FormBits'
import { Chip, Loading, Notice } from './ui'
import { space } from '../theme'

// MOB-44, MOB-47: what a request for material is made of: pick a material, and by when.

/** Nothing typed: what runs low at the site, then what it uses. */
export function MaterialPick({ label, projectId, siteId, taken, onPick }: { label: string; projectId?: string | null; siteId?: string | null; taken: string[]; onPick: (m: CatalogMaterial) => void }) {
  const { t } = useWords()
  const { me } = useSession()
  const materials = useQuery({ queryKey: ['materials'], queryFn: kept('materials', fetchMaterials), enabled: !!me, staleTime: 10 * 60_000 })
  const stock = useQuery({ queryKey: ['stock', siteId], queryFn: kept(`stock:${siteId}`, () => fetchStock(projectId as string, siteId as string)), enabled: !!siteId && !!projectId })
  const [search, setSearch] = React.useState('')
  const all = (materials.data?.items ?? []).filter((m) => m.default_unit_id && !taken.includes(m.id))
  const typed = search.trim().toLowerCase()
  const low = new Set((stock.data ?? []).filter((r) => r.running_low).map((r) => r.material_id))
  const here = new Set((stock.data ?? []).map((r) => r.material_id))
  const shown = (typed ? all.filter((m) => m.name.toLowerCase().includes(typed)) : all.filter((m) => here.has(m.id)).sort((x, y) => Number(low.has(y.id)) - Number(low.has(x.id)))).slice(0, 8)
  return (
    <Field label={label}>
      <Input accessibilityLabel={label} value={search} onChangeText={setSearch} maxLength={80} />
      {materials.isLoading ? <Loading label={t.loading} /> : null}
      {materials.isError && !materials.data ? <Notice text={t.couldNotLoad} /> : null}
      {typed && materials.isSuccess && !shown.length ? <Notice tone="info" text={t.ask.notFound} /> : null}
      <View style={styles.wrap}>
        {shown.map((m) => (
          <Chip
            key={m.id}
            label={low.has(m.id) ? `${m.name} · ${t.low}` : m.name}
            onPress={() => {
              onPick(m)
              setSearch('')
            }}
          />
        ))}
      </View>
    </Field>
  )
}

const WHEN = [0, 1, 3, 7] as const
export type Days = (typeof WHEN)[number] | null

export function ByWhen({ days, onChange }: { days: Days; onChange: (d: Days) => void }) {
  const { t } = useWords()
  return (
    <Field label={t.give.due}>
      <View style={styles.wrap}>
        {WHEN.map((d) => (
          <Chip key={d} label={t.place.whens[d]} selected={days === d} onPress={() => onChange(days === d ? null : d)} />
        ))}
      </View>
    </Field>
  )
}

/** So many days after today (the company's day), as YYYY-MM-DD. */
export function dayAfter(today: string, days: number): string {
  const at = new Date(`${today}T12:00:00Z`)
  at.setUTCDate(at.getUTCDate() + days)
  return at.toISOString().slice(0, 10)
}

const styles = StyleSheet.create({ wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm } })
