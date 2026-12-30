import * as React from 'react'
import { Image, Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery } from '@tanstack/react-query'
import { Camera, X } from 'lucide-react-native'
import { useRouter } from 'expo-router'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { fetchPhotos, type SitePhoto } from '../lib/mesiri'
import { useWords } from '../lib/i18n'
import { words } from '../lib/day'
import { colors, family, font, radius, space } from '../theme'

/** MOB-17: the day's photos of the site. Their links last ten minutes, so they are read again before that and never
 *  kept on the phone. */
export function useDayPhotos(projectId: string | undefined, siteId: string | undefined, date: string) {
  return useQuery({
    queryKey: ['photos', siteId, date],
    queryFn: () => fetchPhotos(projectId as string, siteId as string, date),
    enabled: !!projectId && !!siteId,
    refetchInterval: 8 * 60_000,
  })
}

const title = (p: SitePhoto) => p.caption || words(p.parent_title)

/** Small photos in a row; a tap opens one full size. `add`: a camera tile first. */
export function PhotoStrip({ photos, add, size = 92 }: { photos: SitePhoto[]; add?: boolean; size?: number }) {
  const { t } = useWords()
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const [open, setOpen] = React.useState<SitePhoto | null>(null)
  return (
    <>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row}>
        {add ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={t.takePhoto}
            onPress={() => router.push({ pathname: '/speak', params: { photo: 'camera' } })}
            style={({ pressed }) => [styles.add, { width: size, height: size }, pressed && { opacity: 0.7 }]}
          >
            <Camera size={26} color={colors.onBrand} strokeWidth={2} />
          </Pressable>
        ) : null}
        {photos.map((p) => (
          <Pressable key={p.id} accessibilityRole="imagebutton" accessibilityLabel={title(p) || t.photo} onPress={() => setOpen(p)}>
            <Image source={{ uri: p.url as string }} style={[styles.photo, { width: size, height: size }]} />
          </Pressable>
        ))}
      </ScrollView>
      <Modal visible={!!open} transparent animationType="fade" onRequestClose={() => setOpen(null)}>
        <View style={[styles.full, { paddingTop: insets.top + space.sm, paddingBottom: insets.bottom + space.lg }]}>
          <Pressable accessibilityRole="button" accessibilityLabel={t.close} onPress={() => setOpen(null)} style={styles.close}>
            <X size={20} color="#fff" strokeWidth={2} />
          </Pressable>
          {open ? <Image source={{ uri: open.url as string }} style={{ flex: 1 }} resizeMode="contain" /> : null}
          {open && title(open) ? <Text style={styles.caption}>{title(open)}</Text> : null}
        </View>
      </Modal>
    </>
  )
}

const styles = StyleSheet.create({
  row: { gap: space.sm },
  add: { borderRadius: radius.lg, backgroundColor: colors.brand, alignItems: 'center', justifyContent: 'center' },
  photo: { borderRadius: radius.lg, backgroundColor: colors.sand },
  full: { flex: 1, backgroundColor: 'rgba(15,16,18,0.96)', gap: space.md },
  close: { alignSelf: 'flex-end', marginRight: space.md, width: 48, height: 48, borderRadius: 24, borderWidth: 1, borderColor: 'rgba(255,255,255,0.4)', alignItems: 'center', justifyContent: 'center' },
  caption: { ...font.body, fontFamily: family.semi, color: '#fff', textAlign: 'center', paddingHorizontal: space.lg },
})
