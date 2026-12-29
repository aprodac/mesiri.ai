import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { fetchMaterials, fetchRequests, fetchSiteDay, fetchUnits, type MaterialRequest } from '../../src/lib/mesiri'
import { kept } from '../../src/lib/kept'
import { isOffice, waitingQuery } from '../../src/lib/approvals'
import { recentAttendance, registerWorkers } from '../../src/lib/crew'
import { personName, todayFor, useSession, useSite } from '../../src/lib/session'
import { dayLines, reportOf, words } from '../../src/lib/day'
import { myTasksQuery, openIssuesQuery } from '../../src/lib/work'
import { machinesQuery, ordersQuery } from '../../src/lib/site-ops'
import { useDue } from '../../src/components/WorkRows'
import { useWhen, whatComes } from '../../src/components/OrderRow'
import { useSignal } from '../../src/lib/outbox'
import { ApiError } from '../../src/lib/api'
import { ArrowUpRight, Plus } from 'lucide-react-native'
import { Button, CategoryTile, DayRow, Label, Loading, Notice, ScaleBar, Screen, SectionHead, SiteButton, Status, TimeChip, TitleBlock, type Urgency } from '../../src/components/ui'
import { DutyCard } from '../../src/components/DutyCard'
import { PhotoStrip, useDayPhotos } from '../../src/components/PhotoStrip'
import { OutboxPanel } from '../../src/components/OutboxPanel'
import { category, colors, family, font, radius, space, type Category } from '../../src/theme'

export default function Today() {
  const { t, lang } = useWords()
  const router = useRouter()
  const { me } = useSession()
  const { current, places, loading: placesLoading, error: placesError, reload } = useSite()
  const online = useSignal()
  const date = todayFor(me)
  const siteId = current?.site.id

  const day = useQuery({
    queryKey: ['site-day', siteId, date],
    queryFn: kept(`site-day:${siteId}:${date}`, () => fetchSiteDay(siteId as string, date)),
    enabled: !!siteId,
    refetchInterval: 60_000,
  })

  const photos = useDayPhotos(current?.project.id, siteId, date)

  // MOB-07: what the forms need, loaded while there is signal (and kept), so a form opened on site without it works.
  const signedIn = !!me
  useQuery({ queryKey: ['materials'], queryFn: kept('materials', fetchMaterials), staleTime: 10 * 60_000, enabled: signedIn })
  useQuery({ queryKey: ['units'], queryFn: kept('units', fetchUnits), staleTime: 60 * 60_000, enabled: signedIn })
  useQuery({ ...registerWorkers, enabled: signedIn })
  useQuery({ ...recentAttendance(current?.project.id ?? '', siteId ?? '', date), enabled: signedIn && !!siteId })

  const site = !!siteId
  const tasks = useQuery({ ...myTasksQuery, enabled: signedIn })
  const orders = useQuery({ ...ordersQuery(current?.project.id ?? '', siteId ?? ''), enabled: site })
  const issues = useQuery({ ...openIssuesQuery(current?.project.id ?? '', siteId ?? ''), enabled: site })
  const machines = useQuery({ ...machinesQuery(current?.project.id ?? '', siteId ?? '', date), enabled: site })
  const due = useDue(date)
  const when = useWhen(date)

  // Needs you (MOB-15): the office answered a request, a delivery or a task is due, a problem is still open.
  const requests = useQuery({
    queryKey: ['requests', siteId],
    queryFn: kept(`requests:${siteId}`, () => fetchRequests(current!.project.id, siteId as string)),
    enabled: !!siteId,
  })

  const waiting = useQuery({ ...waitingQuery, enabled: isOffice(me?.role) })

  const hour = new Date().getHours()
  const told = day.data ? dayLines(day.data, t) : []
  // After three, what is not told yet comes first.
  const lines = hour >= 15 ? [...told.filter((l) => l.tone === 'todo'), ...told.filter((l) => l.tone !== 'todo')] : told
  const done = lines.filter((l) => l.tone !== 'todo').length
  const drafts = day.data?.drafts ?? 0
  const dateLabel = new Date(`${date}T12:00:00`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
  const weather = day.data ? reportOf(day.data).conditions.weather : null

  type Need = { key: string; cat: Category; urgency: Urgency; chip: string; what: string; ref: string; act: string; go: () => void }
  const needs: Need[] = []
  const answered = (requests.data?.items ?? []).filter((r: MaterialRequest) => r.status === 'ordered' || r.status === 'sent' || r.status === 'rejected').slice(0, 2)
  for (const r of answered) {
    const line = r.lines[0]
    needs.push({
      key: r.id,
      cat: 'material',
      urgency: r.status === 'rejected' ? 'open' : 'answered',
      chip: (t.status[r.status] ?? r.status).toUpperCase(),
      what: line ? `${line.material} ${Number(line.quantity) || line.quantity} ${line.unit_name || line.unit}` : r.ref,
      ref: [r.ref, r.orders[0]?.vendor_name, r.decision_note].filter(Boolean).join(' · '),
      act: t.see,
      go: () => router.push('/requests'),
    })
  }
  // MOB-24: a manager's own decisions, over all their projects.
  if (waiting.data?.total) {
    needs.unshift({
      key: 'approvals',
      cat: 'work',
      urgency: waiting.data.urgent ? 'overdue' : 'answered',
      chip: t.nWaiting(waiting.data.total).toUpperCase(),
      what: waiting.data.items[0]?.title ?? t.approvals,
      ref: t.approvals,
      act: t.see,
      go: () => router.push('/approvals'),
    })
  }
  for (const o of (orders.data ?? []).filter((x) => x.expected_date && x.expected_date <= date && x.may_receive).slice(0, 2)) {
    const chip = when(o)
    needs.push({ key: o.id, cat: 'material', urgency: chip.urgency, chip: chip.label, what: whatComes(o), ref: `${o.ref} · ${o.vendor_name}`, act: t.orders.receive, go: () => router.push({ pathname: '/order/[id]', params: { id: o.id } }) })
  }
  for (const x of (tasks.data?.items ?? []).filter((x) => x.overdue || x.due_date === date).slice(0, 2)) {
    const chip = due(x)
    needs.push({ key: x.id, cat: x.kind === 'snag' ? 'problem' : 'work', urgency: chip.urgency, chip: chip.label, what: x.title, ref: [x.ref, x.site_name ?? x.project_name].filter(Boolean).join(' · '), act: t.see, go: () => router.push({ pathname: '/task/[id]', params: { id: x.id } }) })
  }
  const open = issues.data ?? []
  if (open.length) {
    needs.push({
      key: 'issues',
      cat: 'problem',
      urgency: 'open',
      chip: t.openProblems(open.length).toUpperCase(),
      what: open[0].narrative || words(open[0].issue_type),
      ref: t.problems,
      act: t.update,
      go: () => (open.length === 1 ? router.push({ pathname: '/problem/[id]', params: { id: open[0].id } }) : router.push('/work')),
    })
  }

  const fleet = new Set((machines.data?.items ?? []).filter((x) => x.event_type === 'day_log').map((x) => x.equipment_id)).size
  const allMachines = fleet + (machines.data?.missing.length ?? 0)
  const toTell = lines.filter((l) => l.tone === 'todo' && l.section !== 'issues').length
  const hello = hour < 12 ? t.hello.morning : hour < 16 ? t.hello.noon : t.hello.evening
  const name = personName(me).split(' ')[0]

  return (
    <Screen>
      <ScrollView
        contentContainerStyle={styles.body}
        refreshControl={<RefreshControl refreshing={day.isRefetching} onRefresh={() => (siteId ? day.refetch() : reload())} />}
      >
        <TitleBlock grid style={{ marginTop: space.sm }}>
          <View style={styles.titleTop}>
            <SiteButton light sub={[current?.project.name, dateLabel].filter(Boolean).join(' · ')} />
            <Pressable
              accessibilityRole="button"
              onPress={() => router.push({ pathname: '/day/[section]', params: { section: 'conditions' } })}
              style={styles.weather}
            >
              <CategoryTile cat="weather" size={28} />
              <View>
                <Text style={styles.weatherTop}>{weather ? t.weatherWord[weather] ?? weather : t.weatherAsk}</Text>
                <Status ok={online} label={online ? t.online : t.offline} light />
              </View>
            </Pressable>
          </View>
          <View style={styles.todayRow}>
            <View style={{ flexShrink: 1 }}>
              <Text style={styles.hello} numberOfLines={1}>
                {name ? `${hello}, ${name}` : hello}
              </Text>
              <Text style={styles.today}>{t.today.toUpperCase()}</Text>
            </View>
            <View style={{ alignItems: 'flex-end' }}>
              <Text style={styles.count}>
                {lines.length ? done : '–'}
                <Text style={{ color: colors.blueprintMid }}>/{lines.length || '–'}</Text>
              </Text>
              <Label tone="light">{t.partsTold}</Label>
            </View>
          </View>
          {lines.length ? <ScaleBar parts={lines.map((l) => ({ cat: l.cat, state: l.tone }))} /> : null}
          <Pressable accessibilityRole="button" onPress={() => router.push('/close')} disabled={!siteId} style={styles.sendRow}>
            <Text style={styles.sendNote} numberOfLines={1}>
              {drafts ? t.toCheck(drafts) : lines.length ? t.closeDay.lead(toTell) : t.reportGoes}
            </Text>
            <Text style={styles.sendLink}>{t.closeDay.title}</Text>
            <ArrowUpRight size={14} color={colors.brand} strokeWidth={2.4} />
          </Pressable>
        </TitleBlock>

        <DutyCard />
        <OutboxPanel />
        {placesLoading ? <Loading label={t.loading} /> : null}
        {!placesLoading && placesError ? <Notice text={t.couldNotLoad} /> : null}
        {!placesLoading && !placesError && places.length === 0 ? <Notice tone="info" text={t.noSites} /> : null}

        {needs.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={t.needsYou} count={needs.length} />
            {needs.map((n) => (
              <Pressable key={n.key} accessibilityRole="button" onPress={n.go} style={({ pressed }) => [styles.need, pressed && { opacity: 0.7 }]}>
                <CategoryTile cat={n.cat} size={40} />
                <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
                  <TimeChip urgency={n.urgency} label={n.chip} />
                  <Text style={font.strong} numberOfLines={1}>
                    {n.what}
                  </Text>
                  <Text style={styles.ref} numberOfLines={1}>
                    {n.ref}
                  </Text>
                </View>
                <Button small kind={n.urgency === 'answered' ? 'secondary' : 'primary'} label={n.act} onPress={n.go} />
              </Pressable>
            ))}
          </View>
        ) : null}

        {siteId ? (
          <>
            {day.isLoading ? <Loading label={t.loading} /> : null}
            {day.isError ? <Notice text={day.error instanceof ApiError ? day.error.message : t.couldNotLoad} /> : null}
            {lines.length ? (
              <View style={{ gap: space.sm }}>
                <SectionHead
                  label={t.theDay}
                  right={<Button small kind="secondary" label={t.add} icon={<Plus size={16} color={colors.ink} strokeWidth={2.4} />} onPress={() => router.push('/quick-add')} />}
                />
                <View style={styles.day}>
                  {lines.map((line, i) => (
                    <DayRow
                      key={line.section}
                      cat={line.cat}
                      last={!allMachines && i === lines.length - 1}
                      title={line.title}
                      detail={line.tone === 'todo' ? t.notToldShort : line.detail}
                      figure={line.figure}
                      state={line.tone}
                      tellLabel={t.tell}
                      onPress={() => router.push({ pathname: '/day/[section]', params: { section: line.section } })}
                    />
                  ))}
                  {allMachines ? (
                    <DayRow
                      cat="machine"
                      last
                      title={t.machines.title}
                      detail={fleet ? t.machines.told(fleet, allMachines) : t.notToldShort}
                      figure={fleet ? `${fleet}/${allMachines}` : null}
                      state={fleet ? 'done' : 'todo'}
                      tellLabel={t.tell}
                      onPress={() => router.push('/machines')}
                    />
                  ) : null}
                </View>
              </View>
            ) : null}
            <View style={{ gap: space.sm }}>
              <SectionHead label={t.photos} count={photos.data?.length || undefined} />
              <PhotoStrip add photos={photos.data ?? []} />
            </View>
          </>
        ) : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 12, paddingBottom: 24, gap: space.lg },
  titleTop: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: space.sm },
  weather: { flexDirection: 'row', alignItems: 'center', gap: 8, backgroundColor: 'rgba(255,255,255,0.12)', borderRadius: 14, paddingVertical: 6, paddingLeft: 6, paddingRight: 10 },
  weatherTop: { fontFamily: family.display, fontSize: 15, color: '#fff' },
  todayRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end' },
  hello: { fontFamily: family.body, fontSize: 14, color: colors.blueprintSoft },
  today: { fontFamily: family.display, fontSize: 44, lineHeight: 44, letterSpacing: 0.5, color: '#fff' },
  count: { fontFamily: family.display, fontSize: 28, lineHeight: 30, color: colors.brand },
  sendRow: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 32 },
  sendNote: { flex: 1, fontFamily: family.body, fontSize: 12, color: colors.blueprintSoft },
  sendLink: { fontFamily: family.display, fontSize: 14, color: colors.brand },
  need: { flexDirection: 'row', alignItems: 'center', gap: 10, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line, borderRadius: radius.lg, padding: 10 },
  ref: { fontFamily: family.mono, fontSize: 11, color: colors.muted },
  day: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line, borderRadius: radius.lg, paddingHorizontal: 2 },
})
