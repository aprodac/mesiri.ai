import * as React from 'react'
import { Pressable, StyleSheet, Text, TextInput, View, type TextInputProps } from 'react-native'
import { useRouter } from 'expo-router'
import { useWords } from '../lib/i18n'
import { buzz } from '../lib/buzz'
import { ApiError } from '../lib/api'
import type { Sent } from '../lib/outbox'
import { Button, Label } from './ui'
import { colors, family, font, radius, space } from '../theme'

// What the forms after MOB-05 share: a labelled field, its input, a figure with − and +, and the Save bar at the thumb.

export function Field({ label, children, right }: { label: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <View style={{ gap: 8 }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <Label tone="ink">{label}</Label>
        {right}
      </View>
      {children}
    </View>
  )
}

export const Input = (props: TextInputProps) => (
  <TextInput placeholderTextColor={colors.faint} {...props} style={[styles.input, props.multiline && styles.multi, props.style]} />
)

/** Digits and one point, as typed ("12.5"). */
export const digits = (s: string) => s.replace(/,/g, '.').replace(/[^0-9.]/g, '').replace(/(\..*)\./g, '$1')

/** A figure with − and + on each side; tap the figure to type it. */
export function Stepper({ label, value, onChange, step = 1, unit, max }: { label: string; value: string; onChange: (v: string) => void; step?: number; unit?: string; max?: number }) {
  const { t } = useWords()
  const move = (by: number) => {
    const next = Math.max(0, Math.min(max ?? 1e9, (Number(value) || 0) + by))
    onChange(String(+next.toFixed(3)))
  }
  const round = (sign: '−' | '+', by: number, name: string) => (
    <Pressable accessibilityRole="button" accessibilityLabel={`${label}: ${name}`} onPress={() => move(by)} style={({ pressed }) => [styles.round, pressed && { backgroundColor: colors.sand }]}>
      <Text style={styles.sign}>{sign}</Text>
    </Pressable>
  )
  return (
    <View style={styles.stepper}>
      {round('−', -step, t.fewer)}
      <TextInput accessibilityLabel={label} value={value} onChangeText={(v) => onChange(digits(v))} keyboardType="decimal-pad" placeholder="0" placeholderTextColor={colors.faint} selectTextOnFocus style={styles.figure} />
      {round('+', step, t.oneMore)}
      {unit ? <Text style={[font.small, { minWidth: 34 }]}>{unit}</Text> : null}
    </View>
  )
}

/** Save at the thumb: what is wrong, then one yellow button; "Saved" or "kept on the phone", then back. */
export function SaveBar({ label, save, check, onSaved, extra }: { label?: string; save: () => Promise<Sent>; check: () => string | null; onSaved?: () => void; /* only when it got through: kept on the phone always goes back */ /** Another way, over the button (after a refusal the person can answer). */ extra?: (e: unknown, again: () => void) => React.ReactNode }) {
  const { t } = useWords()
  const router = useRouter()
  const [state, setState] = React.useState<'idle' | 'busy' | 'saved'>('idle')
  const [wrong, setWrong] = React.useState<string | null>(null)
  const [error, setError] = React.useState<unknown>(null)
  const latest = React.useRef(save)
  latest.current = save
  const go = async () => {
    const no = check()
    setWrong(no)
    setError(null)
    if (no) return buzz('wrong')
    setState('busy')
    try {
      const sent = await latest.current()
      setState('saved')
      if (sent.status === 'queued') setWrong(t.savedOnPhone)
      setTimeout(() => (onSaved && sent.status !== 'queued' ? onSaved() : router.canGoBack() ? router.back() : router.replace('/')), sent.status === 'queued' ? 1800 : 700)
    } catch (e) {
      setState('idle')
      setError(e)
      setWrong(e instanceof ApiError ? e.message : String(e))
    }
  }
  return (
    <View style={styles.footer}>
      {wrong ? (
        <Text accessibilityRole="alert" style={{ color: error ? colors.danger : colors.warn, fontSize: 15 }}>
          {wrong}
        </Text>
      ) : null}
      {error && extra ? extra(error, () => setTimeout(() => void go(), 0)) : null}
      <Button kind="accent" label={state === 'saved' ? `✓ ${t.saved}` : label ?? t.save} busy={state === 'busy'} disabled={state === 'saved'} onPress={() => void go()} />
    </View>
  )
}

const styles = StyleSheet.create({
  input: { minHeight: 54, borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, paddingHorizontal: 14, fontFamily: family.semi, fontSize: 17, color: colors.ink },
  multi: { minHeight: 80, paddingTop: 14, textAlignVertical: 'top', fontFamily: family.body },
  stepper: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  round: { width: 48, height: 48, borderRadius: 24, borderWidth: 1.5, borderColor: colors.field, backgroundColor: colors.card, alignItems: 'center', justifyContent: 'center' },
  sign: { fontFamily: family.display, fontSize: 24, lineHeight: 28, color: colors.ink },
  figure: { minWidth: 72, flexShrink: 1, flexGrow: 1, height: 48, borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, textAlign: 'center', fontFamily: family.display, fontSize: 22, color: colors.ink, fontVariant: ['tabular-nums'] },
  footer: { padding: space.lg, paddingBottom: 24, gap: space.sm, backgroundColor: colors.ground, borderTopWidth: 1, borderTopColor: colors.line },
})
