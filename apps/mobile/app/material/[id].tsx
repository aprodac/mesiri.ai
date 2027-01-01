import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronUp } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { num, show } from '../../src/lib/approvals'
import { mayReverseStock, takeBack } from '../../src/lib/entries'
import { canTakeBack, MOVEMENTS_MOST, MOVEMENTS_PAGE, movementsQuery } from '../../src/lib/material'
import { useSession, useSite } from '../../src/lib/session'
import { AskFirst } from '../../src/components/TakeBack'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Card, Chip, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-66: one material at this site: what came, what went, and what was left after each. A wrong delivery or use of any
// day is taken back here by those the server lets; it stays in the list with its correction.

export default function MaterialPage() {
  const { t } = useWords()
  const m = t.oneMaterial
  const { id, name } = useLocalSearchParams<{ id: string; name?: string }>()
  const { me } = useSession()
  const { current } = useSite()
  const siteId = current?.site.id ?? ''
  const client = useQueryClient()
  const day = useShortDate()
  const [shown, setShown] = React.useState(MOVEMENTS_PAGE)
  const moves = useQuery({ ...movementsQuery(siteId, id, shown), enabled: !!me && !!siteId && !!id, placeholderData: keepPreviousData })
  const [open, setOpen] = React.useState<string | null>(null)
  const [why, setWhy] = React.useState<string | null>(null)
  const list = moves.data?.items ?? []
  const corrected = new Set(list.map((x) => x.reverses_movement_id).filter(Boolean))
  const may = mayReverseStock(me?.role)
  const older = list.length < (moves.data?.total ?? 0)

  return (
    <Screen>
      <BackHeader cat="material" title={name ?? m.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={moves.isRefetching} onRefresh={() => void moves.refetch()} />}>
        {moves.data?.current_balance != null ? (
          <View>
            <Label>{m.here}</Label>
            <Text style={font.title}>{`${show(moves.data.current_balance)} ${moves.data.unit ?? ''}`}</Text>
          </View>
        ) : null}
        {moves.isLoading ? <Loading label={t.loading} /> : null}
        {moves.isError ? <Notice text={moves.error instanceof ApiError ? moves.error.message : t.couldNotLoad} /> : null}
        {list.length ? (
          <Card>
            {list.map((x, i) => {
              const into = x.direction === 'IN'
              const kind = x.reverses_movement_id ? m.correction : (m.kinds[x.movement_reason] ?? x.movement_reason.replace(/_/g, ' ').toLowerCase())
              const undone = corrected.has(x.source_id)
              const back = may && canTakeBack(x, corrected)
              const more = back || !!x.notes
              const sum = `${into ? '+' : '−'} ${show(x.quantity)} ${x.unit}`
              const under = [day(x.occurred_date), x.context, undone ? m.takenBack : null].filter(Boolean).join(' · ')
              return (
                <View key={x.id} style={i > 0 && styles.line}>
                  <Pressable
                    disabled={!more}
                    accessible
                    accessibilityRole={more ? 'button' : undefined}
                    accessibilityState={more ? { expanded: open === x.id } : undefined}
                    accessibilityLabel={`${kind}, ${sum}, ${under}. ${m.after(num(x.running_balance) ? show(x.running_balance) : '0')}`}
                    onPress={() => {
                      setOpen(open === x.id ? null : x.id)
                      setWhy(null)
                    }}
                    style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.sand }]}
                  >
                    <View style={{ flex: 1, gap: 2 }}>
                      <Text style={font.strong}>{kind}</Text>
                      <Text style={font.small}>{under}</Text>
                    </View>
                    <View style={{ alignItems: 'flex-end', gap: 2 }}>
                      <Text style={[font.figure, into && { color: colors.done }, undone && styles.struck]}>{sum}</Text>
                      <Text style={font.small}>{m.after(num(x.running_balance) ? show(x.running_balance) : '0')}</Text>
                    </View>
                    {more ? open === x.id ? <ChevronUp size={18} color={colors.muted} /> : <ChevronDown size={18} color={colors.muted} /> : <View style={{ width: 18 }} />}
                  </Pressable>
                  {open === x.id ? (
                    <View style={styles.more}>
                      {x.notes ? <Text style={font.body}>{x.notes}</Text> : null}
                      {back ? (
                        <>
                          <Label tone="ink">{m.wrong}</Label>
                          <View style={styles.wrap}>
                            {t.entry.reasons.map((r) => (
                              <Chip key={r} label={r} selected={why === r} onPress={() => setWhy(why === r ? null : r)} />
                            ))}
                          </View>
                          {why ? (
                            <AskFirst
                              label={t.entry.takeBack}
                              ask={m.ask(`${show(x.quantity)} ${x.unit}`, into)}
                              yes={m.yes}
                              run={async () => {
                                await takeBack(into ? 'material_receipt' : 'material_usage', x.source_id as string, false, why)
                                setOpen(null)
                                await Promise.all(['stock', 'site-day', 'office', 'money'].map((k) => client.invalidateQueries({ queryKey: [k] })))
                              }}
                            />
                          ) : null}
                        </>
                      ) : null}
                    </View>
                  ) : null}
                </View>
              )
            })}
          </Card>
        ) : null}
        {moves.isSuccess && !list.length ? <Notice tone="info" text={m.none} /> : null}
        {older && shown < MOVEMENTS_MOST ? <Button kind="secondary" label={t.money.older} busy={moves.isPlaceholderData} disabled={moves.isPlaceholderData} onPress={() => setShown(shown + MOVEMENTS_PAGE)} /> : null}
        {older && shown >= MOVEMENTS_MOST ? <Text style={font.small}>{m.rest}</Text> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10 },
  more: { paddingHorizontal: 14, paddingBottom: 12, gap: space.sm },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  struck: { textDecorationLine: 'line-through', color: colors.muted },
})
