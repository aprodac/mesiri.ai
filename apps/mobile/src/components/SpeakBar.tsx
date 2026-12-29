import * as React from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { Mic } from 'lucide-react-native'
import { colors, font, radius, space } from '../theme'
import { useWords } from '../lib/i18n'
import type { VoicePhase } from '../lib/useVoiceNote'

/** "Speak to fill the form": one voice note to Mesiri, at the top of every form. */
export function SpeakBar({ voice }: { voice: { phase: VoicePhase; seconds: number; toggle: () => Promise<void> } }) {
  const { t } = useWords()
  const on = voice.phase === 'recording'
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={on ? t.tapToStop : t.speakToFill}
      disabled={voice.phase === 'sending'}
      onPress={() => void voice.toggle()}
      style={({ pressed }) => [styles.speak, on && styles.speakOn, pressed && { opacity: 0.8 }]}
    >
      <View style={styles.speakIcon}>{on ? <View style={styles.stop} /> : <Mic size={18} color={colors.onBrand} />}</View>
      <View style={{ flex: 1 }}>
        <Text style={[font.button, { color: '#fff' }]}>
          {on ? `${t.listening} · 0:${String(voice.seconds).padStart(2, '0')}` : voice.phase === 'sending' ? t.thinking : t.speakToFill}
        </Text>
        <Text style={[font.tiny, { color: colors.nightMuted }]}>{on ? t.tapToStop : t.speakToFillHint}</Text>
      </View>
    </Pressable>
  )
}

const styles = StyleSheet.create({
  speak: { minHeight: 64, borderRadius: radius.xl, backgroundColor: colors.hero, flexDirection: 'row', alignItems: 'center', gap: space.md, paddingHorizontal: 14, paddingVertical: 10 },
  speakOn: { borderWidth: 3, borderColor: colors.brand },
  speakIcon: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.brand, alignItems: 'center', justifyContent: 'center' },
  stop: { width: 12, height: 12, borderRadius: 2, backgroundColor: colors.onBrand },
})
