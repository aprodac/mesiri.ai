import * as React from 'react'
import { RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQueryClient } from '@tanstack/react-query'
import { Camera, MapPin } from 'lucide-react-native'
import { ask } from '../src/lib/ask'
import { giveReason } from '../src/lib/duty'
import { useWords } from '../src/lib/i18n'
import { takeSelfie } from '../src/lib/selfie'
import { useSite } from '../src/lib/session'
import { useClock } from '../src/lib/time'
import { askLocation, askNotice } from '../src/lib/tracker'
import { useDuty } from '../src/lib/useDuty'
import { DutyDay } from '../src/components/DutyDay'
import { BackHeader, Button, Card, Loading, MesiriPanel, Notice, Screen, SectionHead, SiteButton } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-26: check in with a photo, check out, and this person's own day exactly as the office sees it. What is noted is
// said here before the first check-in and stays on the page.

export default function DutyPage() {
  const { t } = useWords()
  const clock = useClock()
  const client = useQueryClient()
  const { current } = useSite()
  const { info, shift, checkIn, checkOut } = useDuty()
  const [busy, setBusy] = React.useState(false)
  const [note, setNote] = React.useState<{ text: string; tone: 'warn' | 'info' } | null>(null)
  const refresh = () => client.invalidateQueries({ queryKey: ['duty'] })

  const run = async (work: () => Promise<{ text: string; tone: 'warn' | 'info' } | null>) => {
    setBusy(true)
    setNote(null)
    try {
      setNote(await work())
    } catch (e) {
      setNote({ text: e instanceof Error ? e.message : String(e), tone: 'warn' })
    } finally {
      setBusy(false)
    }
  }

  const start = (withPhoto: boolean) =>
    run(async () => {
      const located = await askLocation()
      await askNotice()
      let photo: string | null = null
      if (withPhoto) {
        try {
          photo = await takeSelfie()
        } catch {
          return { text: t.duty.noCamera, tone: 'warn' }
        }
        if (!photo) return null // closed the camera: not checked in
      }
      const sent = await checkIn(photo)
      if (!located) return { text: t.duty.noLocation, tone: 'warn' }
      return sent.status === 'queued' ? { text: t.duty.keptForLater, tone: 'info' } : null
    })

  const stop = () =>
    ask(t.duty.checkOut, t.duty.checkOutAsk, t.duty.checkOut, t.close, () =>
      void run(async () => ((await checkOut()).status === 'queued' ? { text: t.duty.keptForLater, tone: 'info' } : null)),
    )

  return (
    <Screen>
      <BackHeader title={t.duty.title} subtitle={shift ? t.duty.since(clock(shift.started_at)) : info ? t.duty.startBy(info.start_by) : undefined} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={false} onRefresh={refresh} />}>
        {!info ? <Loading label={t.loading} /> : null}
        {info && !info.enabled ? <Notice tone="info" text={t.duty.offNow} /> : null}
        {note ? <Notice text={note.text} tone={note.tone} /> : null}
        {info?.enabled ? (
          <>
            {shift ? (
              <Card style={styles.pad}>
                <View style={styles.line}>
                  <MapPin size={22} color={colors.blueprint} />
                  <Text style={[font.heading, { flex: 1 }]}>{shift.site_name}</Text>
                </View>
                <Text style={font.small}>{t.duty.noticeStays}</Text>
                <Button kind="accent" label={t.duty.checkOut} busy={busy} onPress={stop} />
              </Card>
            ) : (
              <>
                <SiteButton />
                <Notes />
                <Button
                  kind="accent"
                  label={info.agreed ? t.duty.photoIn : t.duty.agree}
                  icon={<Camera size={20} color={colors.ink} />}
                  busy={busy}
                  disabled={!current}
                  onPress={() => void start(true)}
                />
                <Button kind="secondary" label={t.duty.noPhoto} disabled={busy || !current} onPress={() => void start(false)} />
                <Text style={font.small}>{t.duty.noPhotoNote}</Text>
              </>
            )}
            <SectionHead label={t.duty.whatOffice} />
            {info.day?.shifts.length ? (
              <DutyDay day={info.day} onReason={(s, from, reason) => giveReason(s.id, from, reason).then(refresh)} />
            ) : (
              <Text style={font.small}>{t.duty.noneToday}</Text>
            )}
            {shift ? <Notes /> : null}
          </>
        ) : null}
      </ScrollView>
    </Screen>
  )
}

function Notes() {
  const { t } = useWords()
  return (
    <MesiriPanel>
      <Text style={font.heading}>{t.duty.noticeHead}</Text>
      {t.duty.noticePoints.map((p) => (
        <Text key={p} style={font.body}>
          • {p}
        </Text>
      ))}
    </MesiriPanel>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 12, paddingBottom: 32, gap: space.lg },
  pad: { padding: space.md, gap: space.md },
  line: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
})
