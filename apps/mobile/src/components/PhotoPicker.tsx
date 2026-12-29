import * as React from 'react'
import { ActivityIndicator, Image, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { Camera, Images, X } from 'lucide-react-native'
import { Button } from './ui'
import { useWords } from '../lib/i18n'
import { sitePhotos } from '../lib/selfie'
import { colors, font, radius, space } from '../theme'

/** At most this many photos at a time. */
export const MOST_PHOTOS = 10

// MOB-17: photos of the work: taken now or from the gallery, shown small, each removable before it is saved.

export function PhotoPicker({ photos, onChange }: { photos: string[]; onChange: (change: (old: string[]) => string[]) => void }) {
  const { t } = useWords()
  const [busy, setBusy] = React.useState(false)
  const [wrong, setWrong] = React.useState<string | null>(null)
  const add = async (from: 'camera' | 'gallery') => {
    const room = MOST_PHOTOS - photos.length
    if (room <= 0) return setWrong(t.photosFull(MOST_PHOTOS))
    setWrong(null)
    setBusy(true)
    try {
      const got = await sitePhotos(from, room)
      onChange((old) => [...old, ...got].slice(0, MOST_PHOTOS))
    } catch (e) {
      setWrong(e instanceof Error && e.message === 'camera' ? t.cameraDenied : t.photoFailed)
    } finally {
      setBusy(false)
    }
  }
  return (
    <View style={{ gap: space.sm }}>
      {photos.length || busy ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
          {photos.map((uri, i) => (
            <View key={uri}>
              <Image source={{ uri }} style={styles.photo} accessibilityLabel={`${t.photos} ${i + 1}`} />
              <Pressable accessibilityRole="button" accessibilityLabel={`${t.removePhoto} ${i + 1}`} hitSlop={8} onPress={() => onChange((old) => old.filter((x) => x !== uri))} style={styles.remove}>
                <X size={18} color="#fff" strokeWidth={2.4} />
              </Pressable>
            </View>
          ))}
          {busy ? (
            <View style={[styles.photo, styles.busy]}>
              <ActivityIndicator color={colors.ink} />
            </View>
          ) : null}
        </ScrollView>
      ) : null}
      <View style={{ flexDirection: 'row', gap: space.sm }}>
        <View style={{ flex: 1 }}>
          <Button kind="secondary" disabled={busy} label={t.takePhoto} icon={<Camera size={20} color={colors.ink} />} onPress={() => void add('camera')} />
        </View>
        <View style={{ flex: 1 }}>
          <Button kind="secondary" disabled={busy} label={t.fromGallery} icon={<Images size={20} color={colors.ink} />} onPress={() => void add('gallery')} />
        </View>
      </View>
      {wrong ? <Text accessibilityRole="alert" style={[font.small, { color: colors.warn }]}>{wrong}</Text> : null}
    </View>
  )
}

const styles = StyleSheet.create({
  photo: { width: 104, height: 104, borderRadius: radius.md, backgroundColor: colors.sand },
  busy: { alignItems: 'center', justifyContent: 'center' },
  remove: { position: 'absolute', top: 4, right: 4, width: 32, height: 32, borderRadius: 16, backgroundColor: 'rgba(20,21,24,0.65)', alignItems: 'center', justifyContent: 'center' },
})
