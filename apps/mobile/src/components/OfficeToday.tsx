import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { ArrowDownLeft, ArrowUpRight, ChevronRight, HandCoins, IndianRupee, TrendingUp, TriangleAlert, Users, Wallet, type LucideIcon } from 'lucide-react-native'
import { useWords } from '../lib/i18n'
import { num, rupees, rupeesShort, waitingQuery } from '../lib/approvals'
import { officeQueries, type SiteToday } from '../lib/office'
import { todayFor, useSession, useSite } from '../lib/session'
import { useDue } from './WorkRows'
import { myTasksQuery } from '../lib/work'
import { OrderRow } from './OrderRow'
import { OutboxPanel } from './OutboxPanel'
import { Card, CategoryTile, Loading, Notice, Screen, SectionHead, StateMark, TimeChip } from './ui'
import { category, colors, family, font, radius, space, type Category } from '../theme'

// MOB-25: Today for the office: what waits on them, their figures in the order the dashboard's Home gives each role,
// and every site today. A tap on a site opens its day. The figures are read only.

type Figure = { key: string; cat: Category; label: string; value: string; /** The whole amount, said aloud to a screen reader. */ full?: string; hint?: string; tone?: 'bad' }

/** A picture for each figure: money coming in points down to you, money going out points up and away. */
const ICON: Record<string, LucideIcon> = { cash: Wallet, profit: TrendingUp, collect: ArrowDownLeft, pay: ArrowUpRight, wages: HandCoins, budget: TriangleAlert, stage: TriangleAlert }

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
    cash: home.data?.cash_bank ? { key: 'cash', cat: 'money', label: o.cash, value: rupeesShort(home.data.cash_bank.total), full: rupees(home.data.cash_bank.total) } : null,
    profit: home.data ? { key: 'profit', cat: 'money', label: o.profit, value: rupeesShort(home.data.this_month.net_profit), full: rupees(home.data.this_month.net_profit), tone: num(home.data.this_month.net_profit) < 0 ? 'bad' : undefined } : null,
    stage: num(stage.data?.short) > 0 ? { key: 'stage', cat: 'money', label: o.stage, value: rupeesShort(stage.data?.short), full: rupees(stage.data?.short), tone: 'bad' } : null,
    collect: receivables.data ? { key: 'collect', cat: 'money', label: o.collect, value: rupeesShort(receivables.data.outstanding), full: rupees(receivables.data.outstanding), hint: num(receivables.data.buckets['90_plus']) > 0 ? o.over90(rupeesShort(receivables.data.buckets['90_plus'])) : undefined } : null,
    pay: payables.data
      ? {
          key: 'pay',
          cat: 'money',
          label: o.pay,
          value: rupeesShort(payables.data.totals.payable),
          full: rupees(payables.data.totals.payable),
          hint: num(payables.data.totals.overdue) > 0 ? o.overdue(rupeesShort(payables.data.totals.overdue)) : undefined,
          tone: num(payables.data.totals.overdue) > 0 ? 'bad' : undefined,
        }
      : null,
    wages: wages.data ? { key: 'wages', cat: 'people', label: o.wages, value: rupeesShort(wages.data.due), full: rupees(wages.data.due), hint: wages.data.drafts ? o.weeks(wages.data.drafts) : undefined } : null,
    budget: budgeted.length ? over(budgeted) : null,
    gst: home.data?.gst_this_month ? { key: 'gst', cat: 'money', label: o.gst, value: rupeesShort(home.data.gst_this_month.payable), full: rupees(home.data.gst_this_month.payable) } : null,
    tds: num(home.data?.tds_to_deposit) > 0 ? { key: 'tds', cat: 'money', label: o.tds, value: rupeesShort(home.data?.tds_to_deposit), full: rupees(home.data?.tds_to_deposit), hint: o.by7 } : null,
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
  const count = waiting.data?.total ?? 0
  const day = new Date(`${date}T12:00:00`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { weekday: 'short', day: 'numeric', month: 'short' })

  const openSite = (s: SiteToday) => {
    choose(s.site_id)
    router.push('/site-today')
  }

  return (
    <Screen>
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={all.some((x) => x.isRefetching)} onRefresh={() => void Promise.all(all.map((x) => x.refetch()))} />}>
        <View style={styles.top}>
          <Text style={font.display}>{t.today}</Text>
          <Text style={font.body}>{day}</Text>
        </View>
        <OutboxPanel />

        {count ? (
          <Pressable accessibilityRole="button" accessibilityLabel={t.nWaiting(count)} onPress={() => router.push('/approvals')} style={({ pressed }) => [styles.waiting, pressed && { opacity: 0.8 }]}>
            <Text style={styles.waitingCount}>{count}</Text>
            <Text style={styles.waitingText}>{o.toApprove}</Text>
            <View style={styles.go}>
              <ChevronRight size={24} color={colors.onBrand} strokeWidth={2.4} />
            </View>
          </Pressable>
        ) : null}

        {myTasks.length ? (
          <Card>
            {myTasks.map((x, i) => (
              <Pressable key={x.id} accessibilityRole="button" onPress={() => router.push({ pathname: '/task/[id]', params: { id: x.id } })} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && styles.pressed]}>
                <CategoryTile cat="work" size={44} />
                <Text style={[font.strong, { flex: 1 }]} numberOfLines={2}>
                  {x.title}
                </Text>
                <TimeChip {...due(x)} />
              </Pressable>
            ))}
          </Card>
        ) : null}

        {figures.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={o.figures} />
            <View style={styles.figures}>
              {figures.map((f) => (
                <View key={f.key} style={[styles.figure, f.tone === 'bad' && styles.figureBad]} accessible accessibilityLabel={`${f.label}: ${f.full ?? f.value}${f.hint ? `. ${f.hint}` : ''}`}>
                  <View style={styles.figureTop}>
                    <View style={[styles.figureIcon, { backgroundColor: (f.tone === 'bad' ? category.problem : category[f.cat]).tint }]}>
                      {React.createElement(ICON[f.key] ?? IndianRupee, { size: 20, color: (f.tone === 'bad' ? category.problem : category[f.cat]).fg, strokeWidth: 2 })}
                    </View>
                    <Text style={[font.label, { flex: 1, color: colors.ink }]} numberOfLines={2}>
                      {f.label}
                    </Text>
                  </View>
                  <Text style={[font.bigFigure, f.tone === 'bad' && { color: colors.danger }]} numberOfLines={1} adjustsFontSizeToFit>
                    {f.value}
                  </Text>
                  {f.hint ? (
                    <Text style={[font.small, f.tone === 'bad' && { color: colors.warn }]} numberOfLines={2}>
                      {f.hint}
                    </Text>
                  ) : null}
                </View>
              ))}
            </View>
          </View>
        ) : null}

        <View style={{ gap: space.sm }}>
          <SectionHead label={o.sites} />
          {sites.isLoading ? <Loading label={t.loading} /> : null}
          {sites.isError ? <Notice text={t.couldNotLoad} /> : null}
          {sites.isSuccess && !list.length ? <Notice tone="info" text={t.noSites} /> : null}
          {list.length ? (
            <Card>
              {list.map((s, i) => (
                <Pressable key={s.site_id} accessibilityRole="button" onPress={() => openSite(s)} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && styles.pressed]}>
                  <StateMark state={s.last_update_at ? 'done' : 'todo'} size={28} />
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Text style={font.strong} numberOfLines={1}>
                      {s.site_name}
                    </Text>
                    <Text style={font.small} numberOfLines={1}>
                      {s.last_update_at ? s.project_name : o.nothingTold}
                    </Text>
                  </View>
                  {s.open_issues ? (
                    <View style={styles.sign} accessible accessibilityLabel={t.openProblems(s.open_issues)}>
                      <TriangleAlert size={20} color={colors.danger} strokeWidth={2.2} />
                      <Text style={[font.figure, { color: colors.danger }]}>{s.open_issues}</Text>
                    </View>
                  ) : null}
                  {s.workers ? (
                    <View style={styles.sign} accessible accessibilityLabel={o.people(s.workers)}>
                      <Users size={20} color={colors.ink} strokeWidth={2.2} />
                      <Text style={font.figure}>{s.workers}</Text>
                    </View>
                  ) : null}
                  <ChevronRight size={18} color={colors.muted} />
                </Pressable>
              ))}
            </Card>
          ) : null}
        </View>

        {now.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={o.deliveries} count={now.length} />
            <Card>
              {now.slice(0, 3).map((x, i) => (
                <OrderRow key={x.id} order={x} today={date} first={i === 0} before={() => choose(x.site_id)} />
              ))}
            </Card>
          </View>
        ) : null}

      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 14, paddingBottom: 24, gap: space.xl },
  top: { flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between', paddingTop: space.md },
  waiting: { flexDirection: 'row', alignItems: 'center', gap: space.md, backgroundColor: colors.hero, borderRadius: radius.xl, paddingVertical: space.lg, paddingHorizontal: space.lg },
  waitingCount: { fontFamily: family.display, fontSize: 44, lineHeight: 50, color: colors.brand },
  waitingText: { flex: 1, fontFamily: family.display, fontSize: 18, lineHeight: 24, color: '#fff' },
  go: { width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brand, alignItems: 'center', justifyContent: 'center' },
  figures: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  figure: { flexGrow: 1, flexBasis: '46%', gap: 4, padding: 14, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  figureBad: { backgroundColor: colors.warnSoft, borderColor: colors.warnSoft },
  figureTop: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  figureIcon: { width: 36, height: 36, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  sign: { flexDirection: 'row', alignItems: 'center', gap: 5 },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 68, paddingHorizontal: space.md, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  pressed: { backgroundColor: colors.sand },
})
