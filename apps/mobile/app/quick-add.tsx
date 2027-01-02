import * as React from 'react'
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter, type Href } from 'expo-router'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { ClipboardList, PackageOpen, ShoppingCart, type LucideIcon } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { useSite } from '../src/lib/session'
import { ActionTile, styles as shared } from '../src/components/ui'
import { colors, font, radius, space, type Category } from '../src/theme'

// MOB-16: the quick add sheet (Add, in the middle of the bar): each kind of entry in one tap, the site already right.
// A photo opens the camera (MOB-17).

export default function QuickAdd() {
  const { t } = useWords()
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const { current } = useSite()
  const close = () => (router.canGoBack() ? router.back() : router.replace('/'))
  const kinds: { cat: Category; icon?: LucideIcon; label: string; to: Href }[] = [
    { cat: 'people', label: t.attendance, to: '/attendance' },
    { cat: 'work', label: t.workDone, to: { pathname: '/form/[kind]', params: { kind: 'work' } } },
    { cat: 'material', label: t.materialsIn, to: { pathname: '/form/[kind]', params: { kind: 'received' } } },
    { cat: 'material', icon: PackageOpen, label: t.materialsUsed, to: { pathname: '/form/[kind]', params: { kind: 'used' } } },
    { cat: 'material', icon: ShoppingCart, label: t.askForMaterial, to: '/ask' },
    { cat: 'problem', label: t.problems, to: { pathname: '/form/[kind]', params: { kind: 'problem' } } },
    { cat: 'work', icon: ClipboardList, label: t.give.title, to: '/give-task' },
    { cat: 'photo', label: t.photo, to: { pathname: '/photo', params: { from: 'camera' } } },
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
          <Text style={font.title}>{t.quickAdd}</Text>
          <Text style={font.small}>{[current?.project.name, current?.site.name].filter(Boolean).join(' · ')}</Text>
        </View>
        <ScrollView contentContainerStyle={shared.tiles}>
          {kinds.map((k) => (
            <ActionTile key={k.label} cat={k.cat} icon={k.icon} label={k.label} onPress={() => router.replace(k.to)} />
          ))}
        </ScrollView>
      </View>
    </View>
  )
}

const styles = StyleSheet.create({
  shade: { flex: 1, backgroundColor: 'rgba(20,21,24,0.45)' },
  sheet: { backgroundColor: colors.ground, borderTopLeftRadius: radius.xl, borderTopRightRadius: radius.xl, padding: space.lg, gap: space.lg, maxHeight: '88%' },
  handle: { width: 36, height: 4, borderRadius: 2, backgroundColor: colors.field, alignSelf: 'center' },
})
