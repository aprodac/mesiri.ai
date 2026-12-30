import * as React from 'react'
import { ScrollView } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { SaveBar } from '../src/components/FormBits'
import { PhotoPicker } from '../src/components/PhotoPicker'
import { BackHeader, Screen } from '../src/components/ui'
import { useWords } from '../src/lib/i18n'
import { useOutbox } from '../src/lib/outbox'
import { useSite } from '../src/lib/session'
import { space } from '../src/theme'

/** Photos for work already told today, straight on that work (the dashboard's own route); no AI reads them. */
export default function WorkPhotos() {
  const { t } = useWords()
  const outbox = useOutbox()
  const { current } = useSite()
  const { work, name } = useLocalSearchParams<{ work: string; name?: string }>()
  const [photos, setPhotos] = React.useState<string[]>([])
  return (
    <Screen>
      <BackHeader cat="photo" title={t.workPhotos.add} subtitle={name} />
      <ScrollView contentContainerStyle={{ paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32 }}>
        <PhotoPicker photos={photos} onChange={setPhotos} />
      </ScrollView>
      <SaveBar
        check={() => (photos.length ? null : t.workPhotos.none)}
        save={() => outbox.addPhotos(work, photos, name ?? t.workDone, current ? `${current.project.name} · ${current.site.name}` : '')}
      />
    </Screen>
  )
}
