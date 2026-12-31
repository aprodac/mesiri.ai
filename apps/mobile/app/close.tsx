import * as React from 'react'
import { KeyboardAvoidingView, Platform, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter, type Href } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { fetchProjectDay, fetchSiteDay, sendDprNow, setConditions } from '../src/lib/mesiri'
import { kept } from '../src/lib/kept'
import { dayLines, reportOf, SECTION_CATEGORY } from '../src/lib/day'
import { formOf } from '../src/lib/forms'
import { machinesQuery } from '../src/lib/site-ops'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { Field, Input } from '../src/components/FormBits'
import { BackHeader, Button, Card, CategoryTile, DayRow, Label, Loading, Notice, Screen, SectionHead, StateMark } from '../src/components/ui'
import { colors, font, space, type Category } from '../src/theme'

// MOB-19: close the day: what is not told yet (each a tap to its form), tomorrow's plan, what the report says now
// (the dashboard's own preview, GET /dpr/projects/{id}/day), and Send. The report is the project's, so the other
// sites in it are named. Sending with work or attendance missing asks once more.

export default function CloseDay() {
  const { t } = useWords()
  const c = t.closeDay
  const router = useRouter()
  const client = useQueryClient()
  const { me } = useSession()
  const { current } = useSite()
  const date = todayFor(me)
  const projectId = current?.project.id ?? ''
  const siteId = current?.site.id ?? ''
  const day = useQuery({ queryKey: ['site-day', siteId, date], queryFn: kept(`site-day:${siteId}:${date}`, () => fetchSiteDay(siteId, date)), enabled: !!siteId })
  const project = useQuery({ queryKey: ['project-day', projectId, date], queryFn: () => fetchProjectDay(projectId, date), enabled: !!projectId })
  const machines = useQuery({ ...machinesQuery(projectId, siteId, date), enabled: !!siteId })

  const lines = day.data ? dayLines(day.data, t) : []
  const report = day.data ? reportOf(day.data) : null
  // "No work today" needs nothing more; no problem to tell is not something missing.
  const off = report?.conditions.site_working === 'none'
  const needed = (s: string) => s === 'labour' || s === 'work'
  const missing: { key: string; cat: Category; title: string; needed: boolean; to: Href }[] = off
    ? []
    : lines.filter((l) => l.tone === 'todo' && l.section !== 'issues').map((l) => ({ key: l.section, cat: SECTION_CATEGORY[l.section], title: l.title, needed: needed(l.section), to: formOf(l.section) }))
  if (!off && machines.data?.missing.length) missing.push({ key: 'machines', cat: 'machine', title: `${t.machines.title}: ${machines.data.missing.map((m) => m.name).join(', ')}`, needed: false, to: '/machines' })
  missing.sort((a, b) => Number(b.needed) - Number(a.needed))
  const blocking = missing.filter((m) => m.needed)

  const [plan, setPlan] = React.useState<string | null>(null)
  const saved = report?.conditions.tomorrow_plan ?? ''
  const typed = plan ?? saved
  const keepPlan = useMutation({
    mutationFn: () => setConditions(siteId, date, { tomorrow_plan: typed.trim() || null }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['site-day'] })
      void client.invalidateQueries({ queryKey: ['project-day'] })
    },
  })

  const [sure, setSure] = React.useState(false)
  const send = useMutation({
    mutationFn: async () => {
      // Tomorrow's plan typed and not saved yet goes with it.
      if (typed.trim() !== saved.trim()) await keepPlan.mutateAsync()
      return sendDprNow(projectId)
    },
    onSettled: () => client.invalidateQueries({ queryKey: ['project-day'] }),
  })
  const info = project.data?.project
  // WA-279: today's report went, and something was saved after it: it can go again.
  const again = !!info?.sent && !!info.new_since_sent
  const gone = !!info?.sent && !again && !info.send_requested
  const asked = (send.isSuccess && !again) || !!info?.send_requested
  const others = (project.data?.report?.sites ?? []).filter((s) => s.site_name !== current?.site.name)
  const said = (e: unknown) => (e instanceof ApiError ? e.message : String(e))

  return (
    <Screen>
      <BackHeader title={c.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={day.isRefetching} onRefresh={() => void Promise.all([day.refetch(), project.refetch(), machines.refetch()])} />}>
          {day.isLoading ? <Loading label={t.loading} /> : null}
          {day.isError ? <Notice text={said(day.error)} /> : null}
          {missing.length ? (
            <View style={{ gap: space.sm }}>
              <SectionHead label={c.toTell} count={missing.length} />
              <Card>
                {missing.map((m, i) => (
                  <DayRow key={m.key} cat={m.cat} last={i === missing.length - 1} title={m.title} detail={m.needed ? c.needed : t.notToldShort} state="todo" tellLabel={t.tell} onPress={() => router.push(m.to)} />
                ))}
              </Card>
            </View>
          ) : day.isSuccess ? (
            <Notice tone="info" icon={<StateMark state="done" />} text={c.allTold} />
          ) : null}

          {report ? (
            <Field label={c.tomorrow}>
              <Input accessibilityLabel={c.tomorrow} placeholder={c.tomorrowHint} value={typed} onChangeText={setPlan} multiline maxLength={500} />
              {typed.trim() !== saved.trim() ? <Button small kind="secondary" label={t.save} busy={keepPlan.isPending} onPress={() => keepPlan.mutate()} style={{ alignSelf: 'flex-end' }} /> : null}
              {keepPlan.isError ? <Text style={{ color: colors.danger }}>{said(keepPlan.error)}</Text> : null}
            </Field>
          ) : null}

          {report ? (
            <View style={{ gap: space.sm }}>
              <SectionHead label={c.preview} />
              <Card>
                <Fact cat="people" label={c.workers} value={String(report.labour.headcount)} first />
                <Fact cat="work" label={c.works} value={String(report.activity_count)} />
                {report.materials.length ? <Fact cat="material" label={t.materialsWord} value={String(report.materials.length)} /> : null}
                <Fact cat="photo" label={c.photos} value={String(report.evidence_count)} />
                <Fact cat="problem" label={c.problems} value={String(day.data?.day?.open_issues ?? 0)} />
              </Card>
              {day.data?.drafts ? <Text style={font.small}>{c.waitingOffice(day.data.drafts)}</Text> : null}
            </View>
          ) : null}

          {others.length ? (
            <View style={{ gap: space.sm }}>
              <SectionHead label={c.otherSites} count={others.length} />
              <Card>
                {others.map((s, i) => (
                  <View key={s.site_name} style={[styles.fact, i > 0 && styles.line]}>
                    <Text style={[font.strong, { flex: 1 }]}>{s.site_name}</Text>
                    <Label>{s.reported ? c.told : c.notTold}</Label>
                    <StateMark state={s.reported ? 'done' : 'todo'} size={20} />
                  </View>
                ))}
              </Card>
            </View>
          ) : null}
        </ScrollView>
        <View style={styles.footer}>
          {send.isError ? <Text accessibilityRole="alert" style={{ color: colors.danger, fontSize: 15 }}>{said(send.error)}</Text> : null}
          {gone || asked ? (
            <Notice tone="info" icon={<StateMark state="done" />} text={gone ? c.sent : c.asked} />
          ) : (
            <>
              {sure && blocking.length ? <Text accessibilityRole="alert" style={{ color: colors.warn, fontSize: 15 }}>{c.missingFirst(blocking.map((b) => b.title).join(', '))}</Text> : again ? <Text style={font.small}>{c.newSince}</Text> : info?.auto_generate_dpr && info.dpr_send_deadline ? <Text style={font.small}>{c.byItself(info.dpr_send_deadline)}</Text> : null}
              <Button
                kind="accent"
                label={sure && blocking.length ? c.sendAnyway : again ? c.sendAgain : c.send}
                busy={send.isPending}
                disabled={!day.data}
                onPress={() => (blocking.length && !sure ? setSure(true) : send.mutate())}
              />
            </>
          )}
        </View>
      </KeyboardAvoidingView>
    </Screen>
  )
}

function Fact({ cat, label, value, first }: { cat: Category; label: string; value: string; first?: boolean }) {
  return (
    <View style={[styles.fact, !first && styles.line]} accessible accessibilityLabel={`${label}: ${value}`}>
      <CategoryTile cat={cat} size={30} />
      <Text style={[font.strong, { flex: 1 }]}>{label}</Text>
      <Text style={font.bigFigure}>{value}</Text>
    </View>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  fact: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 52, paddingHorizontal: space.md, paddingVertical: 6 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  footer: { padding: space.lg, paddingBottom: 24, gap: space.sm, backgroundColor: colors.ground, borderTopWidth: 1, borderTopColor: colors.line },
})
