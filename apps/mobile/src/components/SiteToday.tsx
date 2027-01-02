import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../lib/i18n'
import { fetchMaterials, fetchRequests, fetchSiteDay, fetchUnits, type MaterialRequest } from '../lib/mesiri'
import { kept } from '../lib/kept'
import { isOffice, waitingQuery } from '../lib/approvals'
import { recentAttendance, registerWorkers } from '../lib/crew'
import { todayFor, useSession, useSite } from '../lib/session'
import { dayLines, reportOf, words } from '../lib/day'
import { formOf } from '../lib/forms'
import { myTasksQuery, openIssuesQuery } from '../lib/work'
import { machinesQuery, ordersQuery } from '../lib/site-ops'
import { useDue } from './WorkRows'
import { useWhen, whatComes } from './OrderRow'
import { useSignal } from '../lib/outbox'
import { ApiError } from '../lib/api'
import { ChevronRight, PackageOpen } from 'lucide-react-native'
import { ActionTile, Button, Card, CategoryTile, Loading, Notice, Screen, SectionHead, SiteButton, Status, styles as shared, TitleBlock, type Urgency } from './ui'
import { DutyCard } from './DutyCard'
import { PhotoStrip, useDayPhotos } from './PhotoStrip'
import { OutboxPanel } from './OutboxPanel'
import { colors, family, font, radius, space, type Category } from '../theme'

/** The site's day. `top`: a header above it, where it is opened from the office home (MOB-25). */
export function SiteToday({ top }: { top?: React.ReactNode }) {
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
  const [all, setAll] = React.useState(false)
  const when = useWhen(date)

  // Needs you (MOB-15): the office answered a request, a delivery or a task is due, a problem is still open.
  const requests = useQuery({
    queryKey: ['requests', siteId],
    queryFn: kept(`requests:${siteId}`, () => fetchRequests(current!.project.id, siteId as string)),
    enabled: !!siteId,
  })

  const waiting = useQuery({ ...waitingQuery, enabled: isOffice(me?.role) })

  const lines = day.data ? dayLines(day.data, t) : []
  const dateLabel = new Date(`${date}T12:00:00`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
  const weather = day.data ? reportOf(day.data).conditions.weather : null

  type Need = { key: string; cat: Category; urgency: Urgency; chip: string; what: string; go: () => void }
  const needs: Need[] = []
  const answered = (requests.data?.items ?? []).filter((r: MaterialRequest) => r.status === 'ordered' || r.status === 'sent' || r.status === 'rejected').slice(0, 2)
  for (const r of answered) {
    const line = r.lines[0]
    needs.push({
      key: r.id,
      cat: 'material',
      urgency: r.status === 'rejected' ? 'open' : 'answered',
      chip: (t.status[r.status] ?? r.status),
      what: line ? `${line.material} ${Number(line.quantity) || line.quantity} ${line.unit_name || line.unit}` : r.ref,
      go: () => router.push('/requests'),
    })
  }
  // MOB-24: a manager's own decisions, over all their projects.
  if (waiting.data?.total) {
    needs.unshift({
      key: 'approvals',
      cat: 'work',
      urgency: waiting.data.urgent ? 'overdue' : 'answered',
      chip: t.nWaiting(waiting.data.total),
      what: waiting.data.items[0]?.title ?? t.approvals,
      go: () => router.push('/approvals'),
    })
  }
  for (const o of (orders.data ?? []).filter((x) => x.expected_date && x.expected_date <= date && x.may_receive).slice(0, 2)) {
    const chip = when(o)
    needs.push({ key: o.id, cat: 'material', urgency: chip.urgency, chip: chip.label, what: whatComes(o), go: () => router.push({ pathname: '/order/[id]', params: { id: o.id } }) })
  }
  for (const x of (tasks.data?.items ?? []).filter((x) => x.overdue || x.due_date === date).slice(0, 2)) {
    const chip = due(x)
    needs.push({ key: x.id, cat: x.kind === 'snag' ? 'problem' : 'work', urgency: chip.urgency, chip: chip.label, what: x.title, go: () => router.push({ pathname: '/task/[id]', params: { id: x.id } }) })
  }
  const open = issues.data ?? []
  if (open.length) {
    needs.push({
      key: 'issues',
      cat: 'problem',
      urgency: 'open',
      chip: t.openProblems(open.length),
      what: open[0].narrative || words(open[0].issue_type),
      go: () => (open.length === 1 ? router.push({ pathname: '/problem/[id]', params: { id: open[0].id } }) : router.push('/work')),
    })
  }

  const fleet = new Set((machines.data?.items ?? []).filter((x) => x.event_type === 'day_log').map((x) => x.equipment_id)).size
  const allMachines = fleet + (machines.data?.missing.length ?? 0)
  // The day as pictures: what is told is green with its figure; a tap on the rest goes straight to its form.
  const tiles = lines
    .filter((l) => l.section !== 'photos')
    .map((l) => ({
      key: l.section as string,
      cat: l.cat,
      icon: l.section === 'used' ? PackageOpen : undefined,
      label: l.title,
      figure: l.section === 'conditions' ? (weather ? (t.weatherWord[weather] ?? weather) : null) : l.section === 'received' || l.section === 'used' ? (l.figure ? t.items(Number(l.figure)) : null) : l.figure,
      state: l.tone,
      go: () => router.push(l.tone === 'todo' ? formOf(l.section) : { pathname: '/day/[section]', params: { section: l.section } }),
    }))
  const shot = lines.find((l) => l.section === 'photos')
  if (shot)
    tiles.push({
      key: 'photos',
      cat: 'photo',
      icon: undefined,
      label: t.photos,
      figure: shot.figure,
      state: shot.tone,
      go: () => router.push(shot.tone === 'todo' ? { pathname: '/photo', params: { from: 'camera' } } : { pathname: '/day/[section]', params: { section: 'photos' } }),
    })
  if (allMachines) tiles.push({ key: 'machines', cat: 'machine', icon: undefined, label: t.machines.title, figure: fleet ? `${fleet}/${allMachines}` : null, state: fleet ? 'done' : 'todo', go: () => router.push('/machines') })
  // A day with no problem is a whole day: problems are not counted as something missing.
  const counted = tiles.filter((x) => x.key !== 'issues')
  const done = counted.filter((x) => x.state !== 'todo').length

  return (
    <Screen>
      {top}
      <ScrollView
        contentContainerStyle={styles.body}
        refreshControl={<RefreshControl refreshing={day.isRefetching} onRefresh={() => (siteId ? day.refetch() : reload())} />}
      >
        <View style={styles.top}>
          <SiteButton sub={current ? `${current.project.name} · ${dateLabel}` : dateLabel} />
          {online ? null : <Status ok={false} label={t.offline} />}
        </View>
        {tiles.length ? (
          <TitleBlock>
            <View style={styles.dayRow}>
              <Text style={styles.count}>{t.doneOf(done, counted.length)}</Text>
              <Pressable accessibilityRole="button" onPress={() => router.push('/close')} style={({ pressed }) => [styles.close, pressed && { opacity: 0.7 }]}>
                <Text style={styles.closeText}>{t.closeDay.title}</Text>
                <ChevronRight size={18} color="#15233f" strokeWidth={2.4} />
              </Pressable>
            </View>
            <View style={styles.bar} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
              {counted.map((x, i) => (
                <View key={x.key} style={[styles.part, i < done && { backgroundColor: colors.brand }]} />
              ))}
            </View>
          </TitleBlock>
        ) : null}

        <DutyCard />
        <OutboxPanel />
        {placesLoading ? <Loading label={t.loading} /> : null}
        {!placesLoading && placesError ? <Notice text={t.couldNotLoad} /> : null}
        {!placesLoading && !placesError && places.length === 0 ? <Notice tone="info" text={t.noSites} /> : null}

        {day.isLoading && siteId ? <Loading label={t.loading} /> : null}
        {day.isError ? <Notice text={day.error instanceof ApiError ? day.error.message : t.couldNotLoad} /> : null}
        {tiles.length ? (
          <View style={shared.tiles}>
            {tiles.map((x) => (
              <ActionTile key={x.key} cat={x.cat} icon={x.icon} label={x.label} figure={x.figure} state={x.state} onPress={x.go} />
            ))}
          </View>
        ) : null}

        {needs.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={t.needsYou} count={needs.length} />
            <Card>
              {(all ? needs : needs.slice(0, NEEDS_SHOWN)).map((n, k) => (
                <Pressable key={n.key} accessibilityRole="button" onPress={n.go} style={({ pressed }) => [styles.need, k > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                  <CategoryTile cat={n.cat} size={44} />
                  <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                    <Text style={font.strong} numberOfLines={2}>
                      {n.what}
                    </Text>
                    <Text style={[styles.when, { color: n.urgency === 'overdue' || n.urgency === 'open' ? colors.warn : n.urgency === 'today' ? colors.brandInk : colors.done }]}>{n.chip}</Text>
                  </View>
                  <ChevronRight size={20} color={colors.muted} />
                </Pressable>
              ))}
            </Card>
            {needs.length > NEEDS_SHOWN && !all ? <Button small kind="text" label={`${t.office.seeAll} (${needs.length})`} onPress={() => setAll(true)} style={{ alignSelf: 'flex-start' }} /> : null}
          </View>
        ) : null}

        {photos.data?.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={t.photos} />
            <PhotoStrip photos={photos.data} />
          </View>
        ) : null}
      </ScrollView>
    </Screen>
  )
}

const NEEDS_SHOWN = 3

const styles = StyleSheet.create({
  body: { paddingHorizontal: 14, paddingBottom: 24, gap: space.lg },
  top: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.sm, paddingTop: space.sm },
  dayRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.md, flexWrap: 'wrap' },
  count: { fontFamily: family.display, fontSize: 22, lineHeight: 28, color: '#fff' },
  close: { flexDirection: 'row', alignItems: 'center', gap: 4, minHeight: 44, borderRadius: radius.pill, backgroundColor: '#fff', paddingLeft: 16, paddingRight: 10 },
  closeText: { fontFamily: family.display, fontSize: 15, color: '#15233f' },
  bar: { flexDirection: 'row', gap: 5 },
  part: { flex: 1, height: 10, borderRadius: 5, backgroundColor: 'rgba(255,255,255,0.25)' },
  need: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 68, paddingHorizontal: space.md, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  when: { fontFamily: family.semi, fontSize: 14, lineHeight: 19 },
})
