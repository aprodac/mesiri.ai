import * as React from 'react'
import { RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { rupees, show } from '../../src/lib/approvals'
import { extraQuery, isOpen, moveExtra } from '../../src/lib/extra'
import { useSession } from '../../src/lib/session'
import { Decision, type Choice } from '../../src/components/Decision'
import { AskFirst } from '../../src/components/TakeBack'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Card, Loading, Notice, Screen } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-68: one piece of extra work: its price, then what the client said. A yes changes the BOQ, so it says so first.

export default function ExtraPage() {
  const { t } = useWords()
  const e = t.extra
  const { id } = useLocalSearchParams<{ id: string }>()
  const { me } = useSession()
  const client = useQueryClient()
  const day = useShortDate()
  const one = useQuery({ ...extraQuery(id), enabled: !!me && !!id })
  const x = one.data
  const open = !!x && isOpen(x)
  const gone = one.error instanceof ApiError && one.error.status === 404
  const facts: [string, string | null][] = x
    ? [
        [e.howMuch, x.unit === 'ls' && Number(x.quantity) === 1 ? null : `${show(x.quantity)} ${x.unit} × ${rupees(x.client_rate)}`],
        [e.adds, x.line ? [x.line.code, x.line.work].filter(Boolean).join(' · ') : null],
        [e.cost, x.cost_estimate !== null ? rupees(x.cost_estimate) : null],
        [e.margin, x.margin !== null ? rupees(x.margin) : null],
        [e.days, x.days_added ? e.extraDays(x.days_added) : null],
        [e.askedBy, [x.asked_by, day(x.asked_on)].filter(Boolean).join(' · ')],
        [e.states[x.status], open ? null : [x.decided_by, x.decided_on ? day(x.decided_on) : null].filter(Boolean).join(' · ') || null],
        [e.done, x.done !== null ? `${show(x.done)} ${x.unit}` : null],
        [e.billed, x.billed !== null ? `${show(x.billed)} ${x.unit}` : null],
      ]
    : []
  const choices: Choice[] = open
    ? [
        { id: 'no', label: e.no, kind: 'secondary', words: { ask: e.whyNo, need: false, ready: [] }, run: (note) => moveExtra(id, 'reject', { note }) },
        { id: 'yes', label: e.yes, kind: 'accent', words: { ask: e.whoYes, need: false, ready: x.asked_by ? [x.asked_by] : [] }, run: (who) => moveExtra(id, 'approve', { decided_by: who }) },
      ]
    : []
  const move = async (to: 'send' | 'cancel') => {
    await moveExtra(id, to)
    await client.invalidateQueries({ queryKey: ['extra'] })
  }
  return (
    <Screen>
      <BackHeader cat="money" title={x?.title ?? e.title} subtitle={x ? [x.ref, x.site].filter(Boolean).join(' · ') : undefined} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={one.isRefetching} onRefresh={() => void one.refetch()} />}>
        {one.isLoading ? <Loading label={t.loading} /> : null}
        {one.isError ? <Notice text={gone ? e.gone : one.error instanceof ApiError ? one.error.message : t.couldNotLoad} /> : null}
        {x ? (
          <>
            <View style={{ gap: 2 }}>
              <Text style={font.title}>{rupees(x.amount)}</Text>
              <Text style={font.body}>{[e.states[x.status], x.waiting_days !== null ? e.waited(x.waiting_days) : null].filter(Boolean).join(' · ')}</Text>
            </View>
            {x.description ? <Text style={font.body}>{x.description}</Text> : null}
            <Card style={{ padding: space.md, gap: space.sm }}>
              {facts.filter(([, v]) => v).map(([name, v]) => (
                <View key={name} style={styles.two}>
                  <Text style={font.small}>{name}</Text>
                  <Text style={[font.strong, { flexShrink: 1, textAlign: 'right' }]}>{v}</Text>
                </View>
              ))}
            </Card>
            {x.decision_note ? <Text style={font.body}>{x.decision_note}</Text> : null}
            {open ? <Notice tone="info" text={e.yesNote} /> : null}
            {x.status === 'draft' ? <AskFirst label={e.tell} ask={`${e.told} ${rupees(x.amount)}`} yes={e.toldYes} run={() => move('send')} /> : null}
            {open ? <AskFirst label={e.drop} ask={e.dropAsk} yes={e.dropYes} run={() => move('cancel')} /> : null}
          </>
        ) : null}
      </ScrollView>
      <Decision choices={choices} stale={['extra', 'work-lines', 'schedule']} back="/extra" />
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  two: { flexDirection: 'row', justifyContent: 'space-between', gap: space.md },
})
