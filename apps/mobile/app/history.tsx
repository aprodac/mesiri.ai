import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { fetchSiteDay } from '../src/lib/mesiri'
import { kept } from '../src/lib/kept'
import { dayLines, words } from '../src/lib/day'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { PhotoStrip, useDayPhotos } from '../src/components/PhotoStrip'
import { BackHeader, Card, CategoryTile, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-21: any past day of the site, to read only. A day already looked at opens with no signal too.

const shift = (iso: string, days: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10)

export default function History() {
  const { t, lang } = useWords()
  const { me } = useSession()
  const { current } = useSite()
  const today = todayFor(me)
  const siteId = current?.site.id
  const [date, setDate] = React.useState(() => shift(today, -1))
  const day = useQuery({ queryKey: ['site-day', siteId, date], queryFn: kept(`site-day:${siteId}:${date}`, () => fetchSiteDay(siteId as string, date)), enabled: !!siteId })
  const photos = useDayPhotos(current?.project.id, siteId, date)
  const lines = day.data ? dayLines(day.data, t).filter((l) => l.tone !== 'todo') : []
  const name = new Date(`${date}T00:00:00Z`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' })

  return (
    <Screen>
      <BackHeader title={t.past.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <View style={styles.days}>
        <Pressable accessibilityRole="button" accessibilityLabel={t.past.before} onPress={() => setDate(shift(date, -1))} style={styles.arrow}>
          <ChevronLeft size={24} color={colors.ink} />
        </Pressable>
        <Text style={[font.heading, { flex: 1, textAlign: 'center' }]}>{name}</Text>
        <Pressable accessibilityRole="button" accessibilityLabel={t.past.after} disabled={date >= today} onPress={() => setDate(shift(date, 1))} style={[styles.arrow, date >= today && { opacity: 0.3 }]}>
          <ChevronRight size={24} color={colors.ink} />
        </Pressable>
      </View>
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={day.isRefetching} onRefresh={() => void day.refetch()} />}>
        {day.isLoading ? <Loading label={t.loading} /> : null}
        {day.isError ? <Notice text={day.error instanceof ApiError ? day.error.message : t.couldNotLoad} /> : null}
        {day.isSuccess && !lines.length ? <Notice tone="info" text={t.past.nothing} /> : null}
        {lines.map((l) => {
          const items = l.section === 'work' || l.section === 'issues' ? (day.data?.items ?? []).filter((i) => i.section === l.section) : []
          return (
            <Card key={l.section} style={styles.card}>
              <View style={styles.top}>
                <CategoryTile cat={l.cat} size={36} />
                <Text style={[font.heading, { flex: 1 }]}>{l.title}</Text>
                {l.figure ? <Text style={font.figure}>{l.figure}</Text> : null}
              </View>
              {items.length ? items.map((i, n) => <Text key={n} style={font.body}>{words(i.title)}</Text>) : l.detail ? <Text style={font.body}>{l.detail}</Text> : null}
              {l.section === 'photos' && photos.data?.length ? <PhotoStrip photos={photos.data} /> : null}
            </Card>
          )
        })}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  days: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: space.md, paddingBottom: space.sm },
  arrow: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.md },
  card: { padding: space.md, gap: space.sm },
  top: { flexDirection: 'row', alignItems: 'center', gap: space.md },
})
