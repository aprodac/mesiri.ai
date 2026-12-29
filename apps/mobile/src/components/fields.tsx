import * as React from 'react'
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native'
import { Mic } from 'lucide-react-native'
import { Label } from './ui'
import { colors, family, radius, space, TOUCH } from '../theme'

// The parts every form is made of: a labelled field, its own mic, and the look of the inputs.

/** A field's own mic: a square beside it; yellow while it listens, a spinner while the words are heard. */
export function FieldMic({ listening, hearing, disabled, label, onPress }: { listening: boolean; hearing: boolean; disabled: boolean; label: string; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={disabled || hearing}
      onPress={onPress}
      style={({ pressed }) => [formStyles.fieldMic, listening && formStyles.fieldMicOn, (pressed || disabled) && { opacity: 0.4 }]}
    >
      {hearing ? <ActivityIndicator color={colors.ink} /> : listening ? <View style={formStyles.stop} /> : <Mic size={20} color={colors.ink} strokeWidth={1.9} />}
    </Pressable>
  )
}

export function Field({ label, tag, children }: { label: string; tag?: React.ReactNode; children: React.ReactNode }) {
  return (
    <View style={{ gap: 8 }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
        <Label tone="ink">{label}</Label>
        {tag}
      </View>
      {children}
    </View>
  )
}

export const formStyles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.xl },
  stop: { width: 12, height: 12, borderRadius: 2, backgroundColor: colors.ink },
  input: { minHeight: 54, borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, paddingHorizontal: 14, fontFamily: family.semi, fontSize: 17, color: colors.ink },
  inputText: { fontFamily: family.semi, fontSize: 17, color: colors.ink, flex: 1 },
  picked: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  big: { fontFamily: family.display, fontSize: 26, letterSpacing: -0.5, fontVariant: ['tabular-nums'] },
  multi: { minHeight: 88, paddingTop: 14, textAlignVertical: 'top', fontFamily: family.body },
  match: { minHeight: TOUCH + 4, justifyContent: 'center', paddingHorizontal: 14, paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.lineSoft, backgroundColor: colors.card },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  withMic: { flexDirection: 'row', gap: space.sm, alignItems: 'stretch' },
  grow: { flex: 1, minWidth: 0 },
  fieldMic: { width: 54, minHeight: 54, borderRadius: 27, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, alignItems: 'center', justifyContent: 'center' },
  fieldMicOn: { backgroundColor: colors.brand, borderColor: colors.brand },
  footer: { padding: space.lg, paddingBottom: 24, backgroundColor: colors.ground, borderTopWidth: 1, borderTopColor: colors.line },
})
