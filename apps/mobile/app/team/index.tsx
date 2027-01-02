import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react-native'
import { ApiError } from '../../src/lib/api'
import { ask } from '../../src/lib/ask'
import { fetchDutyDay, fetchDutySettings, fetchDutySites, saveDutySettings, saveDutySite, type DutySite, type OfficePerson } from '../../src/lib/duty'
import { useWords } from '../../src/lib/i18n'
import { todayFor, useSession } from '../../src/lib/session'
import { useClock } from '../../src/lib/time'
import { askLocation, getFix } from '../../src/lib/tracker'
import { useDuration } from '../../src/components/DutyDay'
import { BackHeader, Button, Card, Chip, Loading, Notice, Screen, SectionHead, StateMark } from '../../src/components/ui'
import { colors, family, font, space } from '../../src/theme'

// MOB-26: the office's day of its site engineers. What needs a look comes first (the server's order); a site's place on
// the map is set by standing there.

const message = (e: unknown) => (e instanceof ApiError ? e.message : String(e))

export default function Team() {
  const { t } = useWords()
  const { me } = useSession()
  const client = useQueryClient()
  const today = todayFor(me)
  const before = new Date(Date.parse(`${today}T12:00:00Z`) - 86_400_000).toISOString().slice(0, 10)
  const [date, setDate] = React.useState(today)
  const settings = useQuery({ queryKey: ['duty-settings'], queryFn: fetchDutySettings })
  const on = !!settings.data?.enabled
  const day = useQuery({ queryKey: ['duty-day', date], queryFn: () => fetchDutyDay(date), enabled: on, refetchInterval: 60_000 })
  const sites = useQuery({ queryKey: ['duty-sites'], queryFn: fetchDutySites, enabled: on })
  const turn = useMutation({
    mutationFn: (enabled: boolean) => saveDutySettings(enabled, settings.data?.start_by ?? '09:30'),
    onSuccess: () => client.invalidateQueries({ queryKey: ['duty-settings'] }),
  })
  const people = day.data?.people ?? []
  const error = settings.error ?? day.error ?? sites.error ?? turn.error

  return (
    <Screen>
      <BackHeader title={t.duty.team} subtitle={day.data ? `${people.filter((p) => p.on_duty).length} ${t.duty.onDutyCount}` : undefined} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={day.isRefetching} onRefresh={() => void day.refetch()} />}>
        {settings.isLoading ? <Loading label={t.loading} /> : null}
        {error ? <Notice text={message(error)} /> : null}
        {settings.data && !on ? (
          <Card style={styles.pad}>
            <Text style={font.heading}>{t.duty.offNow}</Text>
            <Text style={font.body}>{t.duty.offLead}</Text>
            {settings.data.may_change ? (
              <Button kind="accent" label={t.duty.turnOn} busy={turn.isPending} onPress={() => turn.mutate(true)} />
            ) : (
              <Text style={font.small}>{t.duty.adminOnly}</Text>
            )}
          </Card>
        ) : null}
        {on ? (
          <>
            <View style={styles.chips}>
              <Chip label={t.today} selected={date === today} onPress={() => setDate(today)} />
              <Chip label={t.duty.yesterday} selected={date === before} onPress={() => setDate(before)} />
            </View>
            {day.isLoading ? <Loading label={t.loading} /> : null}
            {day.data && !people.length ? <Notice tone="info" text={t.duty.noPeople} /> : null}
            {people.length ? (
              <Card>
                {people.map((p, i) => (
                  <PersonRow key={p.user_id} person={p} date={date} first={i === 0} />
                ))}
              </Card>
            ) : null}
            <SectionHead label={t.duty.sites} />
            <Text style={font.small}>{t.duty.sitesLead}</Text>
            <Card>
              {(sites.data?.items ?? []).map((s, i) => (
                <SiteRow key={s.site_id} site={s} first={i === 0} />
              ))}
            </Card>
            {settings.data?.may_change ? <Button kind="text" label={t.duty.turnOff} busy={turn.isPending} onPress={() => ask(t.duty.team, t.duty.turnOff, t.duty.turnOff, t.close, () => turn.mutate(false))} /> : null}
          </>
        ) : null}
      </ScrollView>
    </Screen>
  )
}

function PersonRow({ person, date, first }: { person: OfficePerson; date: string; first: boolean }) {
  const { t } = useWords()
  const clock = useClock()
  const long = useDuration()
  const router = useRouter()
  const start = person.shifts[0]
  const last = person.shifts.at(-1)
  return (
    <Pressable
      accessibilityRole="button"
      onPress={() => router.push({ pathname: '/team/[user]', params: { user: person.user_id, date } })}
      style={({ pressed }) => [styles.row, !first && styles.line, pressed && { backgroundColor: colors.sand }]}
    >
      <StateMark state={person.flags.length ? 'warn' : start ? 'done' : 'todo'} />
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Text style={font.heading}>{person.name}</Text>
        {start ? (
          <Text style={styles.mono}>
            {t.duty.in} {clock(start.started_at)}
            {last?.ended_at ? ` · ${t.duty.out} ${clock(last.ended_at)}` : person.now ? ` · ${t.duty.state[person.now]}` : ''}
          </Text>
        ) : null}
        {start ? (
          <Text style={font.small}>
            {t.duty.atSiteFor} {long(person.site_minutes)} {t.duty.of(long(person.minutes))}
          </Text>
        ) : null}
        {person.flags.length ? (
          person.flags.map((f, i) => (
            <Text key={i} style={[font.small, { color: colors.warn }]}>
              {f.text}
            </Text>
          ))
        ) : (
          <Text style={font.small}>{start ? t.duty.allGood : t.duty.notIn}</Text>
        )}
      </View>
      <ChevronRight size={20} color={colors.muted} />
    </Pressable>
  )
}

function SiteRow({ site, first }: { site: DutySite; first: boolean }) {
  const { t } = useWords()
  const client = useQueryClient()
  const [busy, setBusy] = React.useState(false)
  const [problem, setProblem] = React.useState('')
  const set = async () => {
    setBusy(true)
    setProblem('')
    const fix = (await askLocation()) ? await getFix() : null
    setBusy(false)
    if (!fix) return setProblem(t.duty.noFix)
    const sure = Math.max(1, Math.round(fix.accuracy_m ?? 999))
    if (sure > 60) return setProblem(t.duty.unsure(sure))
    ask(site.site_name, t.duty.setAsk(site.site_name, sure), t.duty.setHere, t.close, () => {
      saveDutySite(site.site_id, fix.lat, fix.lon, site.radius_m ?? 200)
        .then(() => client.invalidateQueries({ queryKey: ['duty-sites'] }))
        .catch((e) => setProblem(message(e)))
    })
  }
  return (
    <View style={[styles.row, !first && styles.line]}>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Text style={font.strong}>{site.site_name}</Text>
        <Text style={font.small}>
          {site.project_name} · {site.radius_m ? t.duty.within(site.radius_m) : t.duty.notSet}
        </Text>
        {problem ? <Text style={[font.small, { color: colors.warn }]}>{problem}</Text> : null}
      </View>
      <Button small kind="secondary" label={site.radius_m ? t.duty.setAgain : t.duty.setHere} busy={busy} onPress={() => void set()} />
    </View>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 12, paddingBottom: 32, gap: space.lg },
  pad: { padding: space.md, gap: space.md },
  chips: { flexDirection: 'row', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, padding: space.md, minHeight: 64 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  mono: { fontFamily: family.medium, fontSize: 14, color: colors.muted },
})
