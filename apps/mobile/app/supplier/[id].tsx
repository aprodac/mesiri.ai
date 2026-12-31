import { Linking, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { MessageCircle, Phone } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { isOffice, num, rupees } from '../../src/lib/approvals'
import { movesMoney, seesMoney } from '../../src/lib/money'
import { supplierQueries, waNumber } from '../../src/lib/suppliers'
import { useSession } from '../../src/lib/session'
import { useShortDate } from '../../src/components/WorkRows'
import { BackHeader, Button, Card, Label, Loading, Notice, Screen, SectionHead } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-57: one supplier: call or WhatsApp them, their details, and for those who see spending what is owed with the last
// deliveries, bills and payments.

const LAST = 15

export default function SupplierPage() {
  const { t } = useWords()
  const s = t.suppliers
  const { id } = useLocalSearchParams<{ id: string }>()
  const router = useRouter()
  const day = useShortDate()
  const { me } = useSession()
  const q = supplierQueries(me?.user_id ?? '')
  const list = useQuery({ ...q.list, enabled: !!me })
  const v = list.data?.find((x) => x.id === id)
  const money = movesMoney(me?.role)
  const ledger = useQuery({ ...q.ledger(id), enabled: !!me && !!id && money })
  const sum = ledger.data?.summary
  const lines = [...(ledger.data?.lines ?? [])].reverse().slice(0, LAST)
  const facts: [string, string | null | undefined][] = [
    [s.person, v?.contact_person],
    [s.phone, v?.phone],
    [s.address, v?.address],
    [s.gstin, v?.gstin],
    [s.credit, v?.credit_days != null ? s.days(v.credit_days) : null],
  ]
  const known = facts.filter(([, x]) => x)

  return (
    <Screen>
      <BackHeader cat="material" title={v?.name ?? s.title} subtitle={v ? s.kinds[v.kind] : undefined} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void Promise.all([list.refetch(), money ? ledger.refetch() : null])} />}>
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {!v && !list.isLoading ? <Notice text={list.isError ? t.couldNotLoad : s.noneFound} /> : null}
        {v?.phone ? (
          <View style={styles.two}>
            <Button kind="accent" label={s.call} icon={<Phone size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void Linking.openURL(`tel:${v.phone}`)} style={{ flex: 1 }} />
            <Button kind="secondary" label="WhatsApp" icon={<MessageCircle size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void Linking.openURL(`https://wa.me/${waNumber(v.phone as string)}`)} style={{ flex: 1 }} />
          </View>
        ) : null}
        {v && !v.phone ? <Notice tone="info" text={s.noPhone} /> : null}
        {known.length ? (
          <Card>
            {known.map(([label, value], i) => (
              <View key={label} style={[styles.fact, i > 0 && styles.line]}>
                <Label>{label}</Label>
                <Text selectable style={font.body}>{value}</Text>
              </View>
            ))}
          </Card>
        ) : null}
        {v && isOffice(me?.role) ? <Button small kind="secondary" label={s.edit} onPress={() => router.push({ pathname: '/supplier-new', params: { id } })} style={{ alignSelf: 'flex-start' }} /> : null}

        {money && ledger.isLoading ? <Loading label={t.loading} /> : null}
        {money && ledger.isError ? <Notice text={t.couldNotLoad} /> : null}
        {sum ? (
          <View style={{ gap: 2 }}>
            <Label>{num(sum.balance) < 0 ? t.money.paidAhead : s.owed}</Label>
            <Text style={font.title}>{rupees(String(Math.abs(num(sum.balance))))}</Text>
            {num(sum.overdue) > 0 ? <Text style={[font.small, { color: colors.warn }]}>{t.office.overdue(rupees(sum.overdue))}</Text> : null}
            {num(sum.unbilled) > 0 ? <Text style={font.small}>{t.office.unbilled(rupees(sum.unbilled))}</Text> : null}
          </View>
        ) : null}
        {sum && num(sum.balance) > 0 && seesMoney(me?.role) ? <Button small kind="secondary" label={t.money.paySupplier} onPress={() => router.push({ pathname: '/receipt', params: { vendor: id } })} style={{ alignSelf: 'flex-start' }} /> : null}
        {lines.length ? (
          <View style={{ gap: space.sm }}>
            <SectionHead label={s.lately} />
            <Card>
              {lines.map((x, i) => (
                <View key={`${x.kind}${x.id}`} style={[styles.row, i > 0 && styles.line]}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.strong}>{x.title}</Text>
                    <Text style={font.small}>{[day(x.date), x.site ?? x.project].filter(Boolean).join(' · ')}</Text>
                  </View>
                  <Text style={[font.figure, !!x.paid && { color: colors.done }]}>{x.paid ? `− ${rupees(x.paid)}` : rupees(x.owe ?? '0')}</Text>
                </View>
              ))}
            </Card>
          </View>
        ) : null}
        {ledger.isSuccess && !lines.length ? <Text style={font.small}>{s.nothingYet}</Text> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  two: { flexDirection: 'row', gap: space.sm },
  fact: { gap: 2, paddingHorizontal: 14, paddingVertical: 10 },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
