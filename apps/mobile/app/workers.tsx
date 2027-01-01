import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { tradeName } from '../src/lib/attendance'
import { registerWorkers } from '../src/lib/crew'
import { peopleWhoLeft } from '../src/lib/people'
import { useSession } from '../src/lib/session'
import { Input } from '../src/components/FormBits'
import { BackHeader, Card, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-64: the people attendance is marked for; one opens to put the name right, call them, or say they left.

const SHOWN = 100

export default function WorkersPage() {
  const { t, lang } = useWords()
  const p = t.register
  const router = useRouter()
  const { me } = useSession()
  const [gone, setGone] = React.useState(false)
  const [find, setFind] = React.useState('')
  const working = useQuery({ ...registerWorkers, enabled: !!me })
  const left = useQuery({ ...peopleWhoLeft, enabled: !!me && gone })
  const now = gone ? left : working
  const all = now.data ?? []
  const typed = find.trim().toLowerCase()
  const found = all.filter((w) => !typed || w.name.toLowerCase().includes(typed))

  return (
    <Screen>
      <BackHeader cat="people" title={p.title} />
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={now.isRefetching} onRefresh={() => void now.refetch()} />}>
        <View style={styles.wrap}>
          <Chip label={p.now} selected={!gone} onPress={() => setGone(false)} />
          <Chip label={p.left} selected={gone} onPress={() => setGone(true)} />
        </View>
        {all.length > 5 || typed ? <Input accessibilityLabel={p.find} placeholder={p.find} value={find} onChangeText={setFind} /> : null}
        {now.isLoading ? <Loading label={t.loading} /> : null}
        {now.isError ? <Notice text={now.error instanceof ApiError ? now.error.message : t.couldNotLoad} /> : null}
        {found.length ? (
          <Card>
            {found.slice(0, SHOWN).map((w, i) => (
              <Pressable key={w.id} accessibilityRole="button" accessibilityLabel={w.name} onPress={() => router.push({ pathname: '/worker/[id]', params: { id: w.id, name: w.name } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={font.strong}>{w.name}</Text>
                  <Text style={font.small}>{[tradeName(w.trade, lang), w.contractor].filter(Boolean).join(' · ')}</Text>
                </View>
                <ChevronRight size={18} color={colors.muted} />
              </Pressable>
            ))}
          </Card>
        ) : null}
        {found.length > SHOWN ? <Text style={font.small}>{p.more(found.length - SHOWN)}</Text> : null}
        {now.isSuccess && !found.length ? <Notice tone="info" text={all.length ? p.noneFound : gone ? p.nobodyLeft : p.none} /> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
