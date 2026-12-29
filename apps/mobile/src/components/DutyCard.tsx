import { Pressable, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { MapPin } from 'lucide-react-native'
import { useWords } from '../lib/i18n'
import { useClock } from '../lib/time'
import { useDuty } from '../lib/useDuty'
import { colors, font, radius, space } from '../theme'
import { Button, StateMark } from './ui'

/** MOB-26 on Today: check in, or that you are on duty. Shown only where the company turned the mode on. */
export function DutyCard() {
  const { t } = useWords()
  const clock = useClock()
  const router = useRouter()
  const { info, shift } = useDuty()
  if (!info?.enabled) return null
  const open = () => router.push('/duty')
  return (
    <Pressable accessibilityRole="button" onPress={open} style={({ pressed }) => [styles.card, shift && styles.on, pressed && { opacity: 0.7 }]}>
      {shift ? <MapPin size={22} color={colors.blueprint} strokeWidth={2} /> : <StateMark state="todo" />}
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Text style={font.strong}>{shift ? t.duty.since(clock(shift.started_at)) : t.duty.notIn}</Text>
        <Text style={font.tiny} numberOfLines={1}>
          {shift ? shift.site_name : t.duty.startBy(info.start_by)}
        </Text>
      </View>
      <Button small kind={shift ? 'secondary' : 'primary'} label={shift ? t.see : t.duty.imAtSite} onPress={open} />
    </Pressable>
  )
}

const styles = StyleSheet.create({
  card: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, borderRadius: radius.lg, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line },
  on: { backgroundColor: colors.blueprintPale, borderColor: colors.blueprintPale },
})
