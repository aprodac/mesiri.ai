import * as React from 'react'
import { ActivityIndicator, Image, Pressable, ScrollView, StyleSheet, View } from 'react-native'
import { Camera, Images, X } from 'lucide-react-native'
import { Button, Notice } from './ui'
import { useWords } from '../lib/i18n'
import { choosePhotos, takePhoto } from '../lib/photo'
import { colors, radius, space } from '../theme'

/** At most this many photos at a time. */
const MOST = 10

/** Photos of the work, taken now or chosen on the phone, shown small and removable until saved. No AI reads them. */
export function PhotoPicker({ photos, onChange }: { photos: string[]; onChange: (change: (old: string[]) => string[]) => void }) {
  const { t } = useWords()
  const [busy, setBusy] = React.useState(false)
  const [wrong, setWrong] = React.useState<string | null>(null)
  const add = async (from: 'camera' | 'library') => {
    const room = MOST - photos.length
    if (room <= 0) return setWrong(t.workPhotos.most(MOST))
    setWrong(null)
    setBusy(true)
    try {
      const shot = from === 'camera' ? await takePhoto('camera') : null
      const got = from === 'camera' ? (shot ? [shot] : []) : await choosePhotos(room)
      onChange((old) => [...old, ...got].slice(0, MOST))
    } catch (e) {
      setWrong(e instanceof Error && e.message === 'camera' ? t.cameraDenied : t.workPhotos.failed)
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
              <Image source={{ uri }} style={styles.photo} accessibilityLabel={`${t.photo} ${i + 1}`} />
              <Pressable accessibilityRole="button" accessibilityLabel={`${t.workPhotos.remove} ${i + 1}`} hitSlop={8} onPress={() => onChange((old) => old.filter((x) => x !== uri))} style={styles.remove}>
                <X size={18} color="#fff" strokeWidth={2.4} />
              </Pressable>
            </View>
          ))}
          {busy ? (
            <View style={[styles.photo, { alignItems: 'center', justifyContent: 'center' }]}>
              <ActivityIndicator color={colors.ink} />
            </View>
          ) : null}
        </ScrollView>
      ) : null}
      <Button kind="secondary" disabled={busy} label={t.takePhoto} icon={<Camera size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void add('camera')} />
      <Button kind="secondary" disabled={busy} label={t.fromPhone} icon={<Images size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void add('library')} />
      {wrong ? <Notice text={wrong} /> : null}
    </View>
  )
}

const styles = StyleSheet.create({
  photo: { width: 104, height: 104, borderRadius: radius.md, backgroundColor: colors.sand },
  remove: { position: 'absolute', top: 4, right: 4, width: 32, height: 32, borderRadius: 16, backgroundColor: 'rgba(20,21,24,0.65)', alignItems: 'center', justifyContent: 'center' },
})
