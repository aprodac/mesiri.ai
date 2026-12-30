import * as React from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useWords } from '../lib/i18n'
import { amount } from '../lib/day'
import type { Order } from '../lib/site-ops'
import { useShortDate } from './WorkRows'
import { CategoryTile, TimeChip, type Urgency } from './ui'
import { colors, family, font, space } from '../theme'

// MOB-20: an order still to come, on Stock and Today.

export const whatComes = (o: Order) =>
  o.lines
    .filter((l) => Number(l.pending) > 0)
    .map((l) => `${amount(l.pending)} ${l.unit} ${l.material}`)
    .join(', ')

export function useWhen(today: string): (o: Order) => { urgency: Urgency; label: string } {
  const { t } = useWords()
  const date = useShortDate()
  return (o) =>
    !o.expected_date
      ? { urgency: 'tomorrow', label: t.orders.noDate.toUpperCase() }
      : o.expected_date < today
        ? { urgency: 'overdue', label: t.orders.late(date(o.expected_date)).toUpperCase() }
        : o.expected_date === today
          ? { urgency: 'today', label: t.today.toUpperCase() }
          : { urgency: 'tomorrow', label: date(o.expected_date).toUpperCase() }
}

export function OrderChip({ order, today }: { order: Order; today: string }) {
  return <TimeChip {...useWhen(today)(order)} />
}

export function OrderRow({ order, today, first, before }: { order: Order; today: string; first?: boolean; /** Run first: the office picks the order's site. */ before?: () => void }) {
  const router = useRouter()
  const when = useWhen(today)(order)
  const what = whatComes(order)
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${what}. ${order.vendor_name}. ${when.label}`}
      onPress={() => {
        before?.()
        router.push({ pathname: '/order/[id]', params: { id: order.id } })
      }}
      style={({ pressed }) => [styles.row, !first && styles.line, pressed && { backgroundColor: colors.sand }]}
    >
      <CategoryTile cat="material" size={36} />
      <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
        <Text style={styles.name} numberOfLines={2}>
          {what}
        </Text>
        <Text style={font.tiny} numberOfLines={1}>
          {order.vendor_name} · {order.ref}
        </Text>
      </View>
      <TimeChip {...when} />
    </Pressable>
  )
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 68, paddingHorizontal: space.md, paddingVertical: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  name: { fontFamily: family.display, fontSize: 17, lineHeight: 21, letterSpacing: 0.2, color: colors.ink },
})
