import * as React from 'react'
import { Pressable, StyleSheet, Text, View } from 'react-native'
import { useMutation } from '@tanstack/react-query'
import { useWords } from '../lib/i18n'
import { ApiError } from '../lib/api'
import { num, rupees, show, type ClientBill } from '../lib/approvals'
import { colors, family, font, space } from '../theme'
import { digits, Field, Input } from './FormBits'
import { Button, Card, Notice, SectionHead } from './ui'

// A client's bill as it stands, shared by Approvals (MOB-28) and Client bills (MOB-69): what to check, the work, the money.
// With `onQuantity` a line opens to put its quantity right; what was measured stays beside it.

export function BillFacts({ bill: b, onQuantity }: { bill: ClientBill; onQuantity?: (lineId: string, quantity: string) => Promise<unknown> }) {
  const { t } = useWords()
  const [open, setOpen] = React.useState<string | null>(null)
  const lines = b.lines.filter((l) => onQuantity || num(l.quantity) > 0)
  const money: [string, string, boolean?][] = [
    [t.billTotal, rupees(b.gross)],
    ...(num(b.retention) ? [[t.retention, `− ${rupees(b.retention)}`] as [string, string]] : []),
    ...(num(b.advance_recovery) ? [[t.advanceBack, `− ${rupees(b.advance_recovery)}`] as [string, string]] : []),
    ...(num(b.gst) ? [['GST', rupees(b.gst)] as [string, string]] : []),
    ...(num(b.tds) ? [['TDS', `− ${rupees(b.tds)}`] as [string, string]] : []),
    [t.clientPays, rupees(b.net), true],
  ]
  return (
    <>
      {b.warnings.map((w, i) => (
        <Notice key={i} text={w.message} />
      ))}
      <View style={{ gap: space.sm }}>
        <SectionHead label={t.workDone} count={lines.length} />
        <Card>
          {lines.map((l, i) => {
            const inside = (
              <>
                <View style={styles.split}>
                  <Text style={[font.strong, { flex: 1 }]}>{l.work}</Text>
                  <Text style={font.figure}>{rupees(l.amount)}</Text>
                </View>
                <Text style={[font.small, l.edited && { color: colors.warn }]}>
                  {`${show(l.quantity)} ${l.unit ?? ''} × ₹${show(l.client_rate)}`}
                  {l.edited ? ` · ${t.measuredWas(`${show(l.suggested_quantity)} ${l.unit ?? ''}`)}` : ''}
                </Text>
              </>
            )
            return (
              <View key={l.id} style={i > 0 && styles.line}>
                {onQuantity ? (
                  <Pressable accessibilityRole="button" accessibilityLabel={`${l.work}: ${t.bills.change}`} onPress={() => setOpen(open === l.id ? null : l.id)} style={({ pressed }) => [styles.block, pressed && { backgroundColor: colors.sand }]}>
                    {inside}
                  </Pressable>
                ) : (
                  <View style={styles.block}>{inside}</View>
                )}
                {onQuantity && open === l.id ? <Quantity unit={l.unit} now={show(l.quantity)} save={(q) => onQuantity(l.id, q)} done={() => setOpen(null)} /> : null}
              </View>
            )
          })}
        </Card>
      </View>
      <Card>
        {money.map(([name, value, strong], i) => (
          <View key={name} style={[styles.fact, i > 0 && styles.line]}>
            <Text style={[strong ? font.strong : font.body, { flex: 1 }]}>{name}</Text>
            <Text style={strong ? styles.figureStrong : font.figure}>{value}</Text>
          </View>
        ))}
      </Card>
    </>
  )
}

function Quantity({ unit, now, save, done }: { unit: string | null; now: string; save: (q: string) => Promise<unknown>; done: () => void }) {
  const { t } = useWords()
  const [value, setValue] = React.useState(now.replace(/,/g, ''))
  const go = useMutation({ mutationFn: () => save(value), retry: false, networkMode: 'always', onSuccess: done })
  const wrong = value.trim() === '' || !Number.isFinite(Number(value))
  return (
    <View style={styles.edit}>
      <Field label={`${t.bills.toBill}${unit ? ` (${unit})` : ''}`}>
        <Input accessibilityLabel={t.bills.toBill} value={value} onChangeText={(v) => setValue(digits(v))} keyboardType="decimal-pad" selectTextOnFocus />
      </Field>
      {go.isError ? <Notice text={go.error instanceof ApiError ? go.error.message : t.couldNotLoad} /> : null}
      <Button small kind="secondary" label={t.bills.keep} busy={go.isPending} disabled={go.isPending || wrong} onPress={() => go.mutate()} style={{ alignSelf: 'flex-start' }} />
    </View>
  )
}

const styles = StyleSheet.create({
  fact: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48, paddingHorizontal: 14, paddingVertical: 8 },
  figureStrong: { fontFamily: family.display, fontSize: 20, color: colors.ink, fontVariant: ['tabular-nums'] },
  block: { paddingHorizontal: 14, paddingVertical: 12, gap: 3 },
  split: { flexDirection: 'row', gap: space.md },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  edit: { paddingHorizontal: 14, paddingBottom: 14, gap: space.sm },
})
