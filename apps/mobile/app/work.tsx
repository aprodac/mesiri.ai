import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, Text, TextInput, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useMutation, useQuery } from '@tanstack/react-query'
import { PhotoPicker } from '../src/components/PhotoPicker'
import { Field, formStyles } from '../src/components/fields'
import { BackHeader, Button, Chip, Notice, Screen } from '../src/components/ui'
import { ApiError } from '../src/lib/api'
import { useWords } from '../src/lib/i18n'
import { kept } from '../src/lib/kept'
import { fetchActivities, fetchPlaces, fetchUnits, newKey } from '../src/lib/mesiri'
import { useOutbox } from '../src/lib/outbox'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { colors, space } from '../src/theme'

// MOB-17, MOB-18: work done today, by taps: which work (the site's own names first), how much, where, and photos.
// Straight to the route the dashboard uses: no AI reads it, and it works with no signal. Opened on work already saved
// (`activity`), it only adds photos to it.

export default function WorkDone() {
  const { t } = useWords()
  const router = useRouter()
  const outbox = useOutbox()
  const { me } = useSession()
  const { current } = useSite()
  const { activity, name } = useLocalSearchParams<{ activity?: string; name?: string }>()
  const projectId = current?.project.id ?? ''
  const siteId = current?.site.id ?? ''
  const on = !activity && !!projectId

  const recent = useQuery({ queryKey: ['activities', siteId], queryFn: kept(`activities:${siteId}`, () => fetchActivities(projectId, siteId)), enabled: on })
  const units = useQuery({ queryKey: ['units'], queryFn: kept('units', fetchUnits), enabled: on, staleTime: 60 * 60_000 })
  const places = useQuery({ queryKey: ['places', projectId], queryFn: kept(`places:${projectId}`, () => fetchPlaces(projectId)), enabled: on, staleTime: 10 * 60_000 })

  const [key] = React.useState(newKey)
  const [work, setWork] = React.useState('')
  const [quantity, setQuantity] = React.useState('')
  const [unit, setUnit] = React.useState<string | null>(null)
  const [placeId, setPlaceId] = React.useState<string | null>(null)
  const [finished, setFinished] = React.useState(false)
  const [note, setNote] = React.useState('')
  const [photos, setPhotos] = React.useState<string[]>([])
  const [problem, setProblem] = React.useState<string | null>(null)

  // What was wrong is said until something is changed.
  React.useEffect(() => setProblem(null), [work, quantity, unit, photos])

  const names = React.useMemo(() => {
    const seen = new Map<string, string>()
    for (const a of recent.data?.items ?? []) {
      const n = a.work_type?.trim()
      if (n && !seen.has(n.toLowerCase())) seen.set(n.toLowerCase(), n)
    }
    return [...seen.values()].slice(0, 12)
  }, [recent.data])

  const where = current ? `${current.project.name} · ${current.site.name}` : ''
  const amount = Number(quantity.replace(/,/g, '').trim())

  const save = useMutation({
    mutationFn: async () => {
      if (activity) {
        await outbox.addPhotos(activity, photos, name ?? t.workDone, where)
        return 'photos' as const
      }
      const what = work.trim()
      const measured = quantity.trim() ? `${quantity.trim()} ${unit}` : ''
      const sent = await outbox.saveRecord({
        method: 'POST',
        path: '/progress/activities',
        key,
        title: [what, measured].filter(Boolean).join(' · '),
        place: where,
        photoUris: photos,
        body: {
          project_id: projectId,
          site_id: siteId,
          activity_date: todayFor(me),
          work_type: what,
          narrative: note.trim() || what,
          quantities: measured ? [{ quantity: amount, unit, work_type: what }] : [],
          place_id: placeId,
          finished,
        },
      })
      return sent.status
    },
    onSuccess: (how) => {
      const note = how === 'queued' ? t.savedOnPhone : photos.length ? t.photosGoing(photos.length) : null
      setProblem(note)
      setTimeout(() => (router.canGoBack() ? router.back() : router.replace('/')), note ? 1800 : 700)
    },
  })

  const check = (): string | null => {
    if (activity) return photos.length ? null : t.addPhotos
    if (!siteId) return t.noSites
    if (!work.trim()) return t.pickWork
    if (quantity.trim() && !(amount > 0)) return t.enterQuantity
    if (quantity.trim() && !unit) return t.amountNeedsUnit
    return null
  }

  return (
    <Screen>
      <BackHeader cat={activity ? 'photo' : 'work'} title={activity ? t.addPhotos : t.workDone} subtitle={activity ? name : where || undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={formStyles.body} keyboardShouldPersistTaps="handled">
          {activity ? null : (
            <>
              <Field label={t.whichWork}>
                <TextInput accessibilityLabel={t.whichWork} value={work} onChangeText={setWork} placeholder={t.whichWorkHint} placeholderTextColor={colors.faint} style={formStyles.input} />
                {names.length ? (
                  <View style={formStyles.chips}>
                    {names.map((n) => (
                      <Chip key={n} label={n} selected={work.trim().toLowerCase() === n.toLowerCase()} onPress={() => setWork(n)} />
                    ))}
                  </View>
                ) : null}
              </Field>
              <Field label={t.photos}>
                <PhotoPicker photos={photos} onChange={setPhotos} />
              </Field>
              <Field label={t.amountIfMeasured}>
                <TextInput accessibilityLabel={t.amountIfMeasured} value={quantity} onChangeText={setQuantity} keyboardType="decimal-pad" placeholder="0" placeholderTextColor={colors.faint} style={[formStyles.input, formStyles.big]} />
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
                  {(units.data?.items ?? []).map((u) => (
                    <Chip key={u.id} label={u.code} selected={u.code === unit} onPress={() => setUnit(u.code === unit ? null : u.code)} />
                  ))}
                </ScrollView>
              </Field>
              {places.data?.places.length ? (
                <Field label={t.where}>
                  <View style={formStyles.chips}>
                    {places.data.places.map((p) => (
                      <Chip key={p.id} label={p.label} selected={p.id === placeId} onPress={() => setPlaceId(p.id === placeId ? null : p.id)} />
                    ))}
                  </View>
                </Field>
              ) : null}
              <Field label={t.workFinished}>
                <View style={formStyles.chips}>
                  <Chip label={t.goingOn} selected={!finished} onPress={() => setFinished(false)} />
                  <Chip label={t.finished} selected={finished} onPress={() => setFinished(true)} />
                </View>
              </Field>
              <Field label={t.note}>
                <TextInput accessibilityLabel={t.note} value={note} onChangeText={setNote} multiline style={[formStyles.input, formStyles.multi]} />
              </Field>
            </>
          )}
          {activity ? <PhotoPicker photos={photos} onChange={setPhotos} /> : null}
        </ScrollView>
        <View style={[formStyles.footer, { gap: space.sm }]}>
          {problem ? <Notice tone={save.isSuccess ? 'info' : 'warn'} text={problem} /> : null}
          {save.isError ? (
            <Text accessibilityRole="alert" style={{ color: colors.danger, fontSize: 15 }}>
              {save.error instanceof ApiError ? save.error.message : String(save.error)}
            </Text>
          ) : null}
          <Button
            kind="accent"
            label={save.isSuccess ? `✓ ${t.saved}` : t.save}
            busy={save.isPending}
            disabled={save.isSuccess}
            onPress={() => {
              const wrong = check()
              setProblem(wrong)
              if (!wrong) save.mutate()
            }}
          />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  )
}
