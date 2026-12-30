import * as React from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { useRouter, type Href } from 'expo-router'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { Mic } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { useSite } from '../src/lib/session'
import { CategoryTile, Label } from '../src/components/ui'
import { colors, family, font, radius, space, type Category } from '../src/theme'

// MOB-16: the quick add sheet (hold the mic, or Add on Today): each kind of entry in one tap, the site already right.
// A photo opens the camera (MOB-17).

export default function QuickAdd() {
  const { t } = useWords()
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const { current } = useSite()
  const close = () => (router.canGoBack() ? router.back() : router.replace('/'))
  const kinds: { cat: Category; label: string; to: Href }[] = [
    { cat: 'people', label: t.attendance, to: '/attendance' },
    { cat: 'work', label: t.workDone, to: { pathname: '/form/[kind]', params: { kind: 'work' } } },
    { cat: 'material', label: t.materialsIn, to: { pathname: '/form/[kind]', params: { kind: 'received' } } },
    { cat: 'material', label: t.materialsUsed, to: { pathname: '/form/[kind]', params: { kind: 'used' } } },
    { cat: 'material', label: t.askForMaterial, to: '/ask' },
    { cat: 'problem', label: t.problems, to: { pathname: '/form/[kind]', params: { kind: 'problem' } } },
    { cat: 'work', label: t.give.title, to: '/give-task' },
    { cat: 'photo', label: t.photo, to: { pathname: '/speak', params: { photo: 'camera' } } },
    { cat: 'machine', label: t.machines.title, to: '/machines' },
    { cat: 'money', label: t.expense.title, to: '/expense' },
    { cat: 'weather', label: t.weather, to: { pathname: '/day/[section]', params: { section: 'conditions' } } },
  ]
  return (
    <View style={styles.shade}>
      <Pressable accessibilityRole="button" accessibilityLabel={t.close} style={{ flex: 1 }} onPress={close} />
      <View style={[styles.sheet, { paddingBottom: Math.max(insets.bottom, 24) }]}>
        <View style={styles.handle} />
        <View style={{ gap: 2 }}>
          <Label>{[current?.project.name, current?.site.name].filter(Boolean).join(' · ')}</Label>
          <Text style={font.title}>{t.quickAdd}</Text>
        </View>
        <View style={styles.grid}>
          {kinds.map((k) => (
            <Pressable key={k.label} accessibilityRole="button" onPress={() => router.replace(k.to)} style={({ pressed }) => [styles.tile, pressed && { backgroundColor: colors.sand }]}>
              <CategoryTile cat={k.cat} size={40} />
              <Text style={styles.name}>{k.label}</Text>
            </Pressable>
          ))}
          <Pressable accessibilityRole="button" onPress={() => router.replace('/speak')} style={({ pressed }) => [styles.tile, styles.speak, pressed && { opacity: 0.8 }]}>
            <View style={styles.mic}>
              <Mic size={20} color={colors.onBrand} strokeWidth={2.2} />
            </View>
            <Text style={styles.name}>{t.speakToMesiri}</Text>
          </Pressable>
        </View>
      </View>
    </View>
  )
}

const styles = StyleSheet.create({
  shade: { flex: 1, backgroundColor: 'rgba(20,21,24,0.45)' },
  sheet: { backgroundColor: colors.ground, borderTopLeftRadius: radius.xl, borderTopRightRadius: radius.xl, padding: space.lg, gap: space.lg },
  handle: { width: 36, height: 4, borderRadius: 2, backgroundColor: colors.field, alignSelf: 'center' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  tile: { flexGrow: 1, flexBasis: '46%', minHeight: 104, justifyContent: 'space-between', gap: space.sm, padding: space.md, backgroundColor: colors.card, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line },
  speak: { backgroundColor: colors.brandSoft, borderColor: colors.brand },
  mic: { width: 40, height: 40, borderRadius: 20, backgroundColor: colors.brand, alignItems: 'center', justifyContent: 'center' },
  name: { fontFamily: family.display, fontSize: 17, lineHeight: 21, letterSpacing: 0.2, color: colors.ink },
})
