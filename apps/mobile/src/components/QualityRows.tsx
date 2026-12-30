import * as React from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { Camera, X } from 'lucide-react-native'
import { useWords } from '../lib/i18n'
import { takePhoto } from '../lib/photo'
import type { Check, Cube } from '../lib/quality'
import { useShortDate } from './WorkRows'
import { Button, CategoryTile, Chip, Notice, TimeChip, type Urgency } from './ui'
import { colors, family, font, radius, space } from '../theme'

// MOB-36: what the quality pages share: a check's row, a cube set's row, the place chips, one photo to send along.

const row = ({ pressed }: { pressed: boolean }, first?: boolean) => [styles.row, !first && styles.line, pressed && { backgroundColor: colors.sand }]

export function CheckRow({ check, first }: { check: Check; first?: boolean }) {
  const { t } = useWords()
  const q = t.quality
  const router = useRouter()
  const chip: [Urgency, string] = check.state === 'passed' ? ['tomorrow', q.passed] : check.state === 'not_ok' ? ['overdue', q.notOkCount(check.not_ok)] : check.state === 'ready' ? ['today', q.ready] : ['tomorrow', q.left(check.left)]
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${check.title}. ${chip[1]}`} onPress={() => router.push({ pathname: '/quality/[id]', params: { id: check.id } })} style={(s) => row(s, first)}>
      <CategoryTile cat="work" />
      <View style={styles.main}>
        <Text style={styles.name} numberOfLines={2}>{check.title}</Text>
        <Text style={font.tiny}>{[check.ref, check.place_name, check.created_by_name].filter(Boolean).join(' · ')}</Text>
      </View>
      <TimeChip urgency={chip[0]} label={chip[1].toUpperCase()} />
    </Pressable>
  )
}

export function useCubeChip(): (c: Cube) => { urgency: Urgency; label: string } {
  const { t } = useWords()
  const date = useShortDate()
  const q = t.quality
  return (c) => {
    if (c.state === 'passed') return { urgency: 'tomorrow', label: q.passed.toUpperCase() }
    if (c.state === 'low') return { urgency: 'overdue', label: q.low.toUpperCase() }
    if (c.state === 'due') return { urgency: 'today', label: q.dueNow(c.due_age as number).toUpperCase() }
    if (c.state === 'early_low') return { urgency: 'open', label: q.earlyLow.toUpperCase() }
    return { urgency: 'tomorrow', label: (c.due_on ? q.testOn(c.due_age as number, date(c.due_on)) : '').toUpperCase() }
  }
}

export function CubeRow({ cube, first }: { cube: Cube; first?: boolean }) {
  const { t } = useWords()
  const router = useRouter()
  const date = useShortDate()
  const chip = useCubeChip()(cube)
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={`${cube.title}. ${chip.label}`} onPress={() => router.push({ pathname: '/quality/cube/[id]', params: { id: cube.id } })} style={(s) => row(s, first)}>
      <CategoryTile cat="material" />
      <View style={styles.main}>
        <Text style={styles.name} numberOfLines={2}>{cube.title}</Text>
        <Text style={font.tiny}>{[`M${cube.grade}`, t.quality.cast(date(cube.cast_on)), cube.place_name].filter(Boolean).join(' · ')}</Text>
      </View>
      <TimeChip {...chip} />
    </Pressable>
  )
}

export function PlaceChips({ places, value, onChange }: { places: { id: string; label: string }[]; value: string | null; onChange: (id: string | null) => void }) {
  return (
    <View style={styles.wrap}>
      {places.map((p) => (
        <Chip key={p.id} label={p.label} selected={value === p.id} onPress={() => onChange(value === p.id ? null : p.id)} />
      ))}
    </View>
  )
}

/** One photo to send along: take it, or drop the one taken. */
export function OnePhoto({ value, onChange, label }: { value: string | null; onChange: (uri: string | null) => void; label: string }) {
  const { t } = useWords()
  const [denied, setDenied] = React.useState(false)
  const snap = async () => {
    setDenied(false)
    try {
      const uri = await takePhoto('camera')
      if (uri) onChange(uri)
    } catch {
      setDenied(true)
    }
  }
  return (
    <View style={{ gap: space.sm }}>
      {value ? (
        <Pressable accessibilityRole="button" accessibilityLabel={t.orders.dropPhoto} onPress={() => onChange(null)} style={styles.photo}>
          <Camera size={18} color={colors.done} strokeWidth={2} />
          <Text style={[font.strong, { flex: 1 }]}>{t.orders.photoTaken}</Text>
          <X size={18} color={colors.muted} />
        </Pressable>
      ) : (
        <Button kind="secondary" label={label} icon={<Camera size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void snap()} />
      )}
      {denied ? <Notice text={t.cameraDenied} /> : null}
    </View>
  )
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 68, paddingHorizontal: space.md, paddingVertical: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  main: { flex: 1, minWidth: 0, gap: 5 },
  name: { fontFamily: family.display, fontSize: 17, lineHeight: 21, letterSpacing: 0.2, color: colors.ink },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  photo: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 54, paddingHorizontal: space.md, borderRadius: radius.md, backgroundColor: colors.doneSoft },
})
