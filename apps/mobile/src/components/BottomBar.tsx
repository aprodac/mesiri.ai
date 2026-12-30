import * as React from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import type { BottomTabBarProps } from '@react-navigation/bottom-tabs'
import { Hammer, House, Menu, Mic, Package, Stamp } from 'lucide-react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { colors, MIC, radius } from '../theme'
import { useWords } from '../lib/i18n'
import { buzz } from '../lib/buzz'
import { isOffice, waitingQuery } from '../lib/approvals'
import { useSession } from '../lib/session'

// The floating drawing-ink pill (canvas V4): round tab buttons, the one you are on sits on paper; the yellow mic in
// the middle, the same place on every screen. A small yellow dot on a tab means something there needs you.

const ICONS: Record<string, typeof House> = {
  index: House,
  work: Hammer,
  approvals: Stamp,
  site: Package,
  more: Menu,
}

export function BottomBar({ state, navigation, descriptors }: BottomTabBarProps) {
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
    const badge = (route.name === 'approvals' && !!waiting.data?.total) || (descriptors[route.key]?.options as { tabBarBadge?: unknown } | undefined)?.tabBarBadge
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
          <Icon size={22} color={focused ? colors.onBrand : colors.blueprintMid} strokeWidth={2} />
          {badge ? <View style={styles.badge} /> : null}
        </View>
      </Pressable>
    )
  }

  return (
    <View style={[styles.wrap, { paddingBottom: Math.max(insets.bottom, 12) }]}>
      <View style={styles.pill}>
        {tabs.slice(0, 2).map(tab)}
        <View style={styles.slot}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={t.speakToMesiri}
            accessibilityHint={t.quickAdd}
            onPress={() => {
              buzz('mic')
              router.push('/speak')
            }}
            onLongPress={() => router.push('/quick-add')}
            style={({ pressed }) => [styles.mic, pressed && { transform: [{ scale: 0.94 }] }]}
          >
            <Mic size={24} color={colors.onBrand} strokeWidth={2.3} />
          </Pressable>
        </View>
        {tabs.slice(2).map(tab)}
      </View>
    </View>
  )
}

const styles = StyleSheet.create({
  wrap: { backgroundColor: colors.ground, paddingHorizontal: 14, paddingTop: 8 },
  pill: { height: 68, borderRadius: radius.pill, backgroundColor: colors.bar, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 6 },
  slot: { flex: 1, alignItems: 'center', justifyContent: 'center', height: 68 },
  tab: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center' },
  tabOn: { backgroundColor: '#fff' },
  badge: { position: 'absolute', top: 8, right: 9, width: 10, height: 10, borderRadius: 5, backgroundColor: colors.brand, borderWidth: 2, borderColor: colors.bar },
  mic: { width: MIC, height: MIC, borderRadius: MIC / 2, backgroundColor: colors.brand, alignItems: 'center', justifyContent: 'center' },
})
