import * as React from 'react'
import { Image, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { Camera } from 'lucide-react-native'
import { Button, Card, CategoryTile, Notice, SectionHead } from './ui'
import { useWords } from '../lib/i18n'
import { words } from '../lib/day'
import { fetchPhotos, type ReviewItem } from '../lib/mesiri'
import { colors, family, font, radius, space } from '../theme'

// MOB-17: the day's photos, and today's work to add more to. A photo always belongs to a piece of work, so the
// report, the client page and the gallery show it in the right place.

export function DayPhotos({ projectId, siteId, date, works }: { projectId: string; siteId: string; date: string; works: ReviewItem[] }) {
  const { t } = useWords()
  const router = useRouter()
  const photos = useQuery({ queryKey: ['work-photos', siteId], queryFn: () => fetchPhotos(projectId, siteId) })
  const today = (photos.data?.items ?? []).filter((p) => p.work_date === date)
  return (
    <>
      {photos.isError ? <Notice text={t.couldNotLoad} /> : null}
      {today.length ? (
        <View style={{ gap: space.sm }}>
          <SectionHead label={t.toldToday} count={today.length} />
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
            {today.map((p) => (
              <View key={p.id} style={{ width: 148, gap: 4 }}>
                {p.url ? <Image source={{ uri: p.url }} style={styles.photo} accessibilityLabel={words(p.parent_title) || t.photos} /> : <View style={styles.photo} />}
                <Text style={font.tiny} numberOfLines={1}>
                  {words(p.parent_title)}
                </Text>
              </View>
            ))}
          </ScrollView>
        </View>
      ) : photos.isSuccess ? (
        <Notice tone="info" text={t.notToldYet} />
      ) : null}
      {works.length ? (
        <View style={{ gap: space.sm }}>
          <SectionHead label={t.addPhotosTo} />
          <Card>
            {works.map((w, i) => {
              const name = words(w.title) || t.workDone
              return (
                <Pressable
                  key={w.id}
                  accessibilityRole="button"
                  accessibilityLabel={`${t.addPhotos}: ${name}`}
                  onPress={() => router.push({ pathname: '/work', params: { activity: w.id, name } })}
                  style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}
                >
                  <CategoryTile cat="work" size={34} />
                  <Text style={styles.title}>{name}</Text>
                  <Camera size={22} color={colors.ink} strokeWidth={1.9} />
                </Pressable>
              )
            })}
          </Card>
        </View>
      ) : null}
      <Button kind="accent" label={works.length ? t.otherWork : t.addPhotos} icon={<Camera size={20} color={colors.ink} strokeWidth={2} />} onPress={() => router.push('/work')} />
    </>
  )
}

const styles = StyleSheet.create({
  photo: { width: 148, height: 148, borderRadius: radius.md, backgroundColor: colors.sand },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: space.lg, paddingVertical: 10 },
  title: { flex: 1, fontFamily: family.displaySemi, fontSize: 16, lineHeight: 21, letterSpacing: -0.2, color: colors.ink },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
