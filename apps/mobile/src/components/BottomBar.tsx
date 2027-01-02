import * as React from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import type { BottomTabBarProps } from '@react-navigation/bottom-tabs'
import { Hammer, House, Menu, Package, Plus, Stamp } from 'lucide-react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { colors, family, radius } from '../theme'
import { useWords } from '../lib/i18n'
import { isOffice, waitingQuery } from '../lib/approvals'
import { useSession } from '../lib/session'

// The dark bar: an icon with its word for each tab, the one you are on in white, and the yellow Add in the middle, the
// same place on every screen. A number on Approvals is what waits on you.

const ICONS: Record<string, typeof House> = {
  index: House,
  work: Hammer,
  approvals: Stamp,
  site: Package,
  more: Menu,
}

export function BottomBar({ state, navigation }: BottomTabBarProps) {
  const insets = useSafeAreaInsets()
  const router = useRouter()
  const { t } = useWords()
  const labels: Record<string, string> = { index: t.today, work: t.work.title, site: t.stock, approvals: t.approvals, more: t.more }
  // MOB-24, MOB-18: the office decides, the site works: one tab, by role. The other page, and Requests, are under More.
  const { me } = useSession()
  const office = isOffice(me?.role)
  const waiting = useQuery({ ...waitingQuery, enabled: office })
  const tabs = state.routes.filter((r) => r.name in ICONS && r.name !== (office ? 'work' : 'approvals'))

  const tab = (route: (typeof tabs)[number]) => {
    const focused = state.routes[state.index]?.key === route.key
    const Icon = ICONS[route.name]
    const count = route.name === 'approvals' ? waiting.data?.total : 0
    return (
      <Pressable
        key={route.key}
        accessibilityRole="tab"
        accessibilityState={{ selected: focused }}
        accessibilityLabel={labels[route.name]}
        onPress={() => {
          const event = navigation.emit({ type: 'tabPress', target: route.key, canPreventDefault: true })
          if (!focused && !event.defaultPrevented) navigation.navigate(route.name)
        }}
        style={styles.slot}
      >
        <View style={[styles.tab, focused && styles.tabOn]}>
          <Icon size={24} color={focused ? colors.onBrand : '#fff'} strokeWidth={2} />
          {count ? (
            <View style={styles.badge}>
              <Text style={styles.badgeText}>{count > 99 ? '99+' : count}</Text>
            </View>
          ) : null}
        </View>
        <Text numberOfLines={1} style={[styles.word, focused && styles.wordOn]}>
          {labels[route.name]}
        </Text>
      </Pressable>
    )
  }

  return (
    <View style={[styles.wrap, { paddingBottom: Math.max(insets.bottom, 10) }]}>
      <View style={styles.bar}>
        {tabs.slice(0, 2).map(tab)}
        <Pressable accessibilityRole="button" accessibilityLabel={t.add} onPress={() => router.push('/quick-add')} style={({ pressed }) => [styles.slot, pressed && { opacity: 0.7 }]}>
          <View style={styles.add}>
            <Plus size={28} color={colors.onBrand} strokeWidth={2.6} />
          </View>
        </Pressable>
        {tabs.slice(2).map(tab)}
      </View>
    </View>
  )
}

const styles = StyleSheet.create({
  wrap: { backgroundColor: colors.ground, paddingHorizontal: 12, paddingTop: 8 },
  bar: { height: 76, borderRadius: radius.xl, backgroundColor: colors.bar, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 4 },
  slot: { flex: 1, alignItems: 'center', justifyContent: 'center', height: 76, gap: 4 },
  tab: { width: 56, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center' },
  tabOn: { backgroundColor: '#fff' },
  word: { fontFamily: family.medium, fontSize: 12.5, lineHeight: 17, color: colors.blueprintSoft, maxWidth: '100%' },
  wordOn: { fontFamily: family.display, color: '#fff' },
  badge: { position: 'absolute', top: -4, right: 2, minWidth: 20, height: 20, borderRadius: 10, paddingHorizontal: 5, backgroundColor: colors.brand, alignItems: 'center', justifyContent: 'center' },
  badgeText: { fontFamily: family.display, fontSize: 12, color: colors.onBrand },
  add: { width: 56, height: 56, borderRadius: 28, backgroundColor: colors.brand, alignItems: 'center', justifyContent: 'center' },
})
