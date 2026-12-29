import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react-native'
import { useWords } from '../lib/i18n'
import { KIND_CAT, num, rupees, waitingQuery } from '../lib/approvals'
import { officeQueries, type SiteToday } from '../lib/office'
import { personName, todayFor, useSession, useSite } from '../lib/session'
import { useDue } from './WorkRows'
import { myTasksQuery } from '../lib/work'
import { OrderRow } from './OrderRow'
import { OutboxPanel } from './OutboxPanel'
import { Button, Card, CategoryTile, Label, Loading, Notice, PageHero, Screen, SectionHead, TimeChip } from './ui'
import { colors, font, space, type Category } from '../theme'

// MOB-25: Today for the office: what waits on them, their figures in the order the dashboard's Home gives each role,
// and every site today. A tap on a site opens its day. The figures are read only.

type Figure = { key: string; cat: Category; label: string; value: string; hint?: string; tone?: 'bad' }

export function OfficeToday() {
  const { t, lang } = useWords()
  const o = t.office
  const router = useRouter()
  const { me } = useSession()
  const { choose } = useSite()
  const date = todayFor(me)
  const role = (me?.role ?? '').toUpperCase()
  const owner = role !== 'PROJECT_MANAGER' && role !== 'FINANCE'
  const finance = role === 'FINANCE'
  const books = owner || finance
  const q = officeQueries(me?.user_id ?? '', date)
  const waiting = useQuery({ ...waitingQuery, enabled: !!me })
  const tasks = useQuery({ ...myTasksQuery, enabled: !!me })
  const sites = useQuery({ ...q.sites, refetchInterval: 60_000 })
  const orders = useQuery({ ...q.orders, enabled: !finance })
  const home = useQuery({ ...q.books, enabled: books })
  const receivables = useQuery({ ...q.receivables, enabled: books })
  const stage = useQuery({ ...q.stage, enabled: books })
  const payables = useQuery({ ...q.payables, enabled: books })
  const wages = useQuery(q.wages)
  const portfolio = useQuery({ ...q.portfolio, enabled: !finance })
  const all = [waiting, tasks, sites, wages, ...(finance ? [] : [orders, portfolio]), ...(books ? [home, receivables, stage, payables] : [])]
  const due = useDue(date)

  // Grey: a project with no budget yet, which can't be over it.
  const budgeted = (portfolio.data?.projects ?? []).filter((p) => p.colour !== 'grey')
  const figure: Record<string, Figure | null> = {
    cash: home.data?.cash_bank ? { key: 'cash', cat: 'money', label: o.cash, value: rupees(home.data.cash_bank.total), hint: o.accounts(home.data.cash_bank.accounts.length) } : null,
    profit: home.data ? { key: 'profit', cat: 'money', label: o.profit, value: rupees(home.data.this_month.net_profit), tone: num(home.data.this_month.net_profit) < 0 ? 'bad' : undefined } : null,
    stage: num(stage.data?.short) > 0 ? { key: 'stage', cat: 'money', label: o.stage, value: rupees(stage.data?.short), tone: 'bad' } : null,
    collect: receivables.data ? { key: 'collect', cat: 'money', label: o.collect, value: rupees(receivables.data.outstanding), hint: num(receivables.data.buckets['90_plus']) > 0 ? o.over90(rupees(receivables.data.buckets['90_plus'])) : undefined } : null,
    pay: payables.data
      ? {
          key: 'pay',
          cat: 'money',
          label: o.pay,
          value: rupees(payables.data.totals.payable),
          hint: num(payables.data.totals.overdue) > 0 ? o.overdue(rupees(payables.data.totals.overdue)) : num(payables.data.totals.unbilled) > 0 ? o.unbilled(rupees(payables.data.totals.unbilled)) : undefined,
          tone: num(payables.data.totals.overdue) > 0 ? 'bad' : undefined,
        }
      : null,
    wages: wages.data ? { key: 'wages', cat: 'people', label: o.wages, value: rupees(wages.data.due), hint: wages.data.drafts ? o.weeks(wages.data.drafts) : undefined } : null,
    budget: budgeted.length ? over(budgeted) : null,
    gst: home.data?.gst_this_month ? { key: 'gst', cat: 'money', label: o.gst, value: rupees(home.data.gst_this_month.payable) } : null,
    tds: num(home.data?.tds_to_deposit) > 0 ? { key: 'tds', cat: 'money', label: o.tds, value: rupees(home.data?.tds_to_deposit), hint: o.by7 } : null,
  }
  function over(projects: { name: string; colour: string }[]): Figure {
    const red = projects.filter((p) => p.colour === 'red')
    return { key: 'budget', cat: 'problem', label: o.budget, value: o.of(red.length, projects.length), hint: red.map((p) => p.name).join(', ') || undefined, tone: red.length ? 'bad' : undefined }
  }
  const order = finance ? ['cash', 'stage', 'pay', 'wages', 'collect', 'gst', 'tds'] : owner ? ['cash', 'profit', 'stage', 'collect', 'pay', 'wages', 'budget'] : ['wages', 'budget']
  const figures = order.map((k) => figure[k]).filter((f): f is Figure => !!f)

  const coming = (orders.data?.items ?? []).filter((x) => x.status === 'open' || x.status === 'part')
  const now = coming.filter((x) => x.expected_date && x.expected_date <= date).sort((a, b) => (a.expected_date ?? '').localeCompare(b.expected_date ?? ''))
  const myTasks = (tasks.data?.items ?? []).filter((x) => x.overdue || x.due_date === date).slice(0, 2)
  const list = [...(sites.data?.items ?? [])].sort((a, b) => Number(!!b.last_update_at) - Number(!!a.last_update_at) || a.project_name.localeCompare(b.project_name))
  const people = list.reduce((n, s) => n + s.workers, 0)
  const hour = new Date().getHours()
  const hello = hour < 12 ? t.hello.morning : hour < 16 ? t.hello.noon : t.hello.evening
  const name = personName(me).split(' ')[0]
  const day = new Date(`${date}T12:00:00`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { weekday: 'short', day: 'numeric', month: 'short' })

  const told = (s: SiteToday) => [s.workers ? o.people(s.workers) : null, s.work_items ? o.work(s.work_items) : null, s.open_issues ? t.openProblems(s.open_issues) : null].filter(Boolean).join(' · ')
  const openSite = (s: SiteToday) => {
    choose(s.site_id)
    router.push('/site-today')
  }

  return (
    <Screen>
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={all.some((x) => x.isRefetching)} onRefresh={() => void Promise.all(all.map((x) => x.refetch()))} />}>
        <PageHero title={t.today} over={`${name ? `${hello}, ${name}` : hello} · ${day}`} figure={sites.data ? people : null} figureLabel={o.atSites} />
        <OutboxPanel />

        {waiting.data?.total || myTasks.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={t.needsYou} count={(waiting.data?.total ?? 0) + myTasks.length} />
            <Card>
              {(waiting.data?.items ?? []).slice(0, 3).map((w, i) => (
                <Pressable key={`${w.kind}${w.id}`} accessibilityRole="button" onPress={() => router.push('/approvals')} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && styles.pressed]}>
                  <CategoryTile cat={KIND_CAT[w.kind] ?? 'work'} size={36} />
                  <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                    <Text style={font.strong} numberOfLines={1}>
                      {w.title}
                    </Text>
                    <Text style={font.tiny} numberOfLines={1}>
                      {[w.project_name, w.site_name].filter(Boolean).join(' · ')}
                    </Text>
                  </View>
                  <ChevronRight size={18} color={colors.muted} />
                </Pressable>
              ))}
              {myTasks.map((x, i) => (
                <Pressable key={x.id} accessibilityRole="button" onPress={() => router.push({ pathname: '/task/[id]', params: { id: x.id } })} style={({ pressed }) => [styles.row, (i > 0 || !!waiting.data?.total) && styles.line, pressed && styles.pressed]}>
                  <CategoryTile cat="work" size={36} />
                  <Text style={[font.strong, { flex: 1 }]} numberOfLines={1}>
                    {x.title}
                  </Text>
                  <TimeChip {...due(x)} />
                </Pressable>
              ))}
            </Card>
            {(waiting.data?.total ?? 0) > 3 ? <Button small kind="secondary" label={`${o.seeAll} (${waiting.data?.total})`} onPress={() => router.push('/approvals')} style={{ alignSelf: 'flex-start' }} /> : null}
          </View>
        ) : null}

        {figures.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={o.figures} />
            <Card>
              {figures.map((f, i) => (
                <View key={f.key} style={[styles.row, i > 0 && styles.line]} accessible accessibilityLabel={`${f.label}: ${f.value}${f.hint ? `. ${f.hint}` : ''}`}>
                  <CategoryTile cat={f.cat} size={36} />
                  <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                    <Text style={font.strong}>{f.label}</Text>
                    {f.hint ? <Text style={font.tiny}>{f.hint}</Text> : null}
                  </View>
                  <Text style={[font.bigFigure, f.tone === 'bad' && { color: colors.danger }]}>{f.value}</Text>
                </View>
              ))}
            </Card>
            <Text style={font.tiny}>{o.onDashboard}</Text>
          </View>
        ) : null}

        {coming.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={o.deliveries} right={<Label>{now.length ? o.stillComing(coming.length) : undefined}</Label>} />
            <Card>
              {(now.length ? now : coming).slice(0, 4).map((x, i) => (
                <OrderRow key={x.id} order={x} today={date} first={i === 0} before={() => choose(x.site_id)} />
              ))}
            </Card>
          </View>
        ) : null}

        <View style={{ gap: space.sm }}>
          <SectionHead label={o.sites} count={list.length || undefined} />
          {sites.isLoading ? <Loading label={t.loading} /> : null}
          {sites.isError ? <Notice text={t.couldNotLoad} /> : null}
          {sites.isSuccess && !list.length ? <Notice tone="info" text={t.noSites} /> : null}
          {list.length ? (
            <Card>
              {list.map((s, i) => (
                <Pressable key={s.site_id} accessibilityRole="button" onPress={() => openSite(s)} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && styles.pressed]}>
                  <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
                    <Label>{s.project_name}</Label>
                    <Text style={font.heading} numberOfLines={1}>
                      {s.site_name}
                    </Text>
                    <Text style={font.small}>{told(s) || o.nothingTold}</Text>
                  </View>
                  <ChevronRight size={18} color={colors.muted} />
                </Pressable>
              ))}
            </Card>
          ) : null}
        </View>
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 12, paddingBottom: 24, gap: space.lg },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: space.md, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  pressed: { backgroundColor: colors.sand },
})
