import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { num, rupees, show } from '../../src/lib/approvals'
import { cancelReturn, RETURN_STALE, returnCollected, returnQuery, settleReturn } from '../../src/lib/returns'
import { useSession } from '../../src/lib/session'
import { useShortDate } from '../../src/components/WorkRows'
import { Decision, type Choice } from '../../src/components/Decision'
import { BackHeader, Card, Label, Loading, Notice, Screen, TimeChip } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-41: one return: collected by the supplier, then made good (replaced, or taken off a bill); or not going after all.

export default function ReturnPage() {
  const { t } = useWords()
  const b = t.returns
  const date = useShortDate()
  const { me } = useSession()
  const { id } = useLocalSearchParams<{ id: string }>()
  const read = useQuery({ ...returnQuery(id), enabled: !!me })
  const r = read.data
  const settled: Choice[] = r?.may_settle && !r.may_send
    ? [
        { id: 'credit', label: b.credit, kind: 'secondary', words: { ask: b.creditNote, need: false, ready: [] }, run: (note) => settleReturn(id, 'credit', note) },
        { id: 'replaced', label: b.replaced, kind: 'accent', run: () => settleReturn(id, 'replacement', '') },
      ]
    : []
  const choices: Choice[] = [
    ...(r?.may_cancel ? [{ id: 'cancel', label: b.notGoing, kind: 'secondary' as const, words: { ask: b.whyNot, need: true, ready: [] }, run: (why: string) => cancelReturn(id, why) }] : []),
    ...(r?.may_send ? [{ id: 'sent', label: b.collected, kind: 'accent' as const, words: { ask: b.byWhom, need: false, ready: [] }, run: (by: string) => returnCollected(id, by) }] : []),
    ...settled,
  ]
  return (
    <Screen>
      <BackHeader cat="material" title={r?.vendor_name ?? b.title} subtitle={r ? `${r.ref} · ${r.site_name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {read.isLoading ? <Loading label={t.loading} /> : null}
          {read.isError && !r ? <Notice text={read.error instanceof ApiError ? read.error.message : t.couldNotLoad} /> : null}
          {r ? (
            <>
              <View style={{ alignItems: 'flex-start', gap: space.sm }}>
                <TimeChip urgency={r.status === 'waiting' ? 'today' : r.status === 'sent' ? 'answered' : 'tomorrow'} label={b.status[r.status].toUpperCase()} />
                <Label>{date(r.returned_on)}</Label>
                {r.notes ? <Text style={font.body}>{r.notes}</Text> : null}
              </View>
              <Card>
                {r.lines.map((l, i) => (
                  <View key={l.id} style={[styles.line, i > 0 && styles.next]}>
                    <Text style={font.heading}>{l.material}</Text>
                    <Text style={font.body}>
                      {show(l.quantity)} {l.unit} · {b.reasons[l.reason]}
                    </Text>
                  </View>
                ))}
              </Card>
              {num(r.total) > 0 ? <Text style={font.title}>{b.worth(rupees(r.total))}</Text> : null}
            </>
          ) : null}
        </ScrollView>
        <Decision choices={choices} stale={RETURN_STALE} back="/site" />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg },
  line: { padding: space.md, gap: 4 },
  next: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
