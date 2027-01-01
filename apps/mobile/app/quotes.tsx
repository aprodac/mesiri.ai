import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { asksPrices, quoteQueries, type Quotation } from '../src/lib/quotes'
import { useSession } from '../src/lib/session'
import { useShortDate } from '../src/components/WorkRows'
import { BackHeader, Button, Card, Loading, Notice, Screen, SectionHead, TimeChip } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-59: prices asked from suppliers: what is still open first, then the last ones. Asking starts at a site's request, or here (MOB-63).

const PAST = 20

export default function QuotesPage() {
  const { t } = useWords()
  const q = t.quotes
  const { me } = useSession()
  const list = useQuery({ ...quoteQueries(me?.user_id ?? '').list, enabled: !!me })
  const live = (x: Quotation) => x.status === 'open' || x.status === 'ready'
  const all = list.data ?? []
  const router = useRouter()
  return (
    <Screen>
      <BackHeader cat="material" title={q.title} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void list.refetch()} />}>
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {list.isError ? <Notice text={list.error instanceof ApiError ? list.error.message : t.couldNotLoad} /> : null}
        {list.isSuccess && !all.length ? <Notice tone="info" text={q.none} /> : null}
        <Rows label={q.open} rows={all.filter(live)} />
        {asksPrices(me?.role) ? <Button kind="accent" label={q.ask} onPress={() => router.push('/quote-ask')} /> : null}
        <Rows label={q.past} rows={all.filter((x) => !live(x)).slice(0, PAST)} />
      </ScrollView>
    </Screen>
  )
}

function Rows({ label, rows }: { label: string; rows: Quotation[] }) {
  const { t } = useWords()
  const router = useRouter()
  const day = useShortDate()
  if (!rows.length) return null
  return (
    <View style={{ gap: space.sm }}>
      <SectionHead label={label} count={rows.length} />
      <Card>
        {rows.map((x, i) => (
          <Pressable key={x.id} accessibilityRole="button" accessibilityLabel={`${x.ref} ${x.lines.map((l) => l.material).join(', ')}`} onPress={() => router.push({ pathname: '/quote/[id]', params: { id: x.id } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
            <View style={{ flex: 1, gap: 4, alignItems: 'flex-start' }}>
              <Text style={font.small}>{[x.ref, x.site_name, day(x.created_at)].join(' · ')}</Text>
              <Text style={font.strong}>{x.lines.map((l) => l.material).join(', ')}</Text>
              <TimeChip urgency={x.status === 'ready' ? 'today' : x.status === 'awarded' ? 'answered' : 'tomorrow'} label={t.quotes.status[x.status].toUpperCase()} />
              {x.status === 'open' || x.status === 'ready' ? <Text style={font.small}>{t.quotes.came(x.counts.quoted, x.suppliers.length - x.counts.declined)}</Text> : null}
            </View>
            <ChevronRight size={18} color={colors.muted} />
          </Pressable>
        ))}
      </Card>
    </View>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, paddingHorizontal: 14, paddingVertical: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
