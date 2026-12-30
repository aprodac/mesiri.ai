import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { useSession } from '../../src/lib/session'
import { confirmSiteDay, daysWaited, finishTask, KIND_CAT, KIND_ORDER, rupees, waitingQuery, type WaitingItem, type WaitingKind } from '../../src/lib/approvals'
import { Button, Card, CategoryTile, Chip, Loading, Notice, PageHero, Screen, SectionHead, TimeChip } from '../../src/components/ui'
import { colors, family, font, space } from '../../src/theme'

// MOB-24: everything waiting for this person, over all their projects, urgent first (the server's order). A site's
// day and a task are done on the row; anything with money, a quantity or a choice is opened first, then decided.

export default function Approvals() {
  const { t } = useWords()
  const { me } = useSession()
  const list = useQuery({ ...waitingQuery, enabled: !!me })
  const [kind, setKind] = React.useState<WaitingKind | null>(null)
  const items = list.data?.items ?? []
  const kinds = KIND_ORDER.filter((k) => items.some((i) => i.kind === k))
  // The last of a kind was decided: back to all of them.
  const chosen = kind && kinds.includes(kind) ? kind : null
  const shown = items.filter((i) => !chosen || i.kind === chosen)
  const groups = [
    { label: t.urgent, items: shown.filter((i) => i.urgent) },
    { label: t.waitingRest, items: shown.filter((i) => !i.urgent) },
  ].filter((g) => g.items.length)

  return (
    <Screen>
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => list.refetch()} />}>
        <PageHero over={me?.org_name ?? me?.organization_name ?? ''} title={t.approvals} figure={list.data ? list.data.total : null} figureLabel={t.waitingWord} />
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {list.isError ? <Notice text={list.error instanceof ApiError ? list.error.message : t.couldNotLoad} /> : null}
        {list.data?.unavailable.length ? <Notice text={t.couldNotCheck(list.data.unavailable.map((k) => t.kinds[k]).join(', '))} /> : null}
        {list.data && !items.length ? <Notice tone="info" text={t.nothingWaiting} /> : null}
        {kinds.length > 1 ? (
          <View style={styles.chips}>
            <Chip label={`${t.all} ${items.length}`} selected={!chosen} onPress={() => setKind(null)} />
            {kinds.map((k) => (
              <Chip key={k} label={`${t.kinds[k]} ${items.filter((i) => i.kind === k).length}`} selected={chosen === k} onPress={() => setKind(chosen === k ? null : k)} />
            ))}
          </View>
        ) : null}
        {groups.map((g) => (
          <View key={g.label} style={{ gap: space.sm }}>
            <SectionHead label={g.label} count={g.items.length} />
            <Card>
              {g.items.map((item, i) => (
                <Row key={`${item.kind}-${item.id}`} item={item} first={i === 0} today={list.data?.today ?? ''} />
              ))}
            </Card>
          </View>
        ))}
        {list.data && items.length < list.data.total ? <Text style={font.small}>{t.showingFirst(items.length, list.data.total)}</Text> : null}
      </ScrollView>
    </Screen>
  )
}

function Row({ item, first, today }: { item: WaitingItem; first: boolean; today: string }) {
  const { t } = useWords()
  const router = useRouter()
  const client = useQueryClient()
  const days = daysWaited(item.since, today)
  const quick =
    item.kind === 'site_report' && item.site_id && item.date
      ? { label: t.confirmAll, run: () => confirmSiteDay(item.site_id as string, item.date as string) as Promise<unknown> }
      : item.kind === 'task'
        ? { label: t.taskDone, run: () => finishTask(item.id) }
        : null
  const act = useMutation({
    mutationFn: () => quick!.run(),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ['approvals'] })
      void client.invalidateQueries({ queryKey: ['site-day'] })
    },
  })
  return (
    <View style={[styles.row, !first && styles.line]}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${t.kinds[item.kind]}: ${item.title}`}
        onPress={() => router.push(item.kind === 'stock_count' ? { pathname: '/count', params: { id: item.id } } : { pathname: '/approval/[kind]', params: { kind: item.kind, id: item.id } })}
        style={({ pressed }) => [styles.open, pressed && { opacity: 0.6 }]}
      >
        <CategoryTile cat={KIND_CAT[item.kind]} size={40} />
        <View style={{ flex: 1, minWidth: 0, gap: 3 }}>
          <View style={styles.top}>
            <TimeChip urgency={item.urgent ? 'overdue' : 'tomorrow'} label={(days ? t.waitedDays(days) : t.today).toUpperCase()} />
            {Number(item.amount) ? <Text style={styles.amount}>{rupees(item.amount)}</Text> : null}
          </View>
          <Text style={styles.title}>{item.title}</Text>
          {item.detail ? <Text style={font.small}>{item.detail}</Text> : null}
          <Text style={styles.where}>{[item.project_name, item.site_name].filter(Boolean).join(' · ')}</Text>
        </View>
        <ChevronRight size={20} color={colors.muted} />
      </Pressable>
      {quick ? <Button small kind="secondary" label={act.isSuccess ? `✓ ${t.saved}` : quick.label} busy={act.isPending} disabled={act.isSuccess} onPress={() => act.mutate()} style={{ marginLeft: 52 }} /> : null}
      {act.isError ? (
        <Text accessibilityRole="alert" style={[font.small, { color: colors.danger, marginLeft: 52 }]}>
          {act.error instanceof ApiError ? act.error.message : String(act.error)}
        </Text>
      ) : null}
    </View>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 12, paddingBottom: 24, gap: space.lg },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { paddingHorizontal: space.md, paddingVertical: 14, gap: space.sm },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  open: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  top: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space.sm },
  amount: { fontFamily: family.display, fontSize: 18, color: colors.ink, fontVariant: ['tabular-nums'] },
  title: { fontFamily: family.display, fontSize: 17, lineHeight: 21, letterSpacing: 0.2, color: colors.ink },
  where: { fontFamily: family.mono, fontSize: 11, color: colors.muted },
})
