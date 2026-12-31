import * as React from 'react'
import { Linking, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { ChevronRight, Phone } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { isOffice } from '../src/lib/approvals'
import { supplierQueries, VENDOR_KINDS, type VendorKind } from '../src/lib/suppliers'
import { useSession } from '../src/lib/session'
import { Input } from '../src/components/FormBits'
import { BackHeader, Button, Card, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-57: find a supplier and call them. Kept on the phone, so a number is there with no signal.

export default function SuppliersPage() {
  const { t } = useWords()
  const s = t.suppliers
  const router = useRouter()
  const { me } = useSession()
  const list = useQuery({ ...supplierQueries(me?.user_id ?? '').list, enabled: !!me })
  const [find, setFind] = React.useState('')
  const [kind, setKind] = React.useState<VendorKind | null>(null)
  const all = list.data ?? []
  const kinds = VENDOR_KINDS.filter((k) => all.some((v) => v.kind === k))
  const typed = find.trim().toLowerCase()
  const shown = all.filter((v) => (!kind || v.kind === kind) && (!typed || [v.name, v.contact_person, v.phone].some((x) => x?.toLowerCase().includes(typed))))

  return (
    <Screen>
      <BackHeader cat="material" title={s.title} />
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void list.refetch()} />}>
        {all.length > 5 ? <Input accessibilityLabel={s.find} placeholder={s.find} value={find} onChangeText={setFind} /> : null}
        {kinds.length > 1 ? (
          <View style={styles.wrap}>
            {kinds.map((k) => (
              <Chip key={k} label={s.kinds[k]} selected={kind === k} onPress={() => setKind(kind === k ? null : k)} />
            ))}
          </View>
        ) : null}
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {list.isError ? <Notice text={list.error instanceof ApiError ? list.error.message : t.couldNotLoad} /> : null}
        {shown.length ? (
          <Card>
            {shown.map((v, i) => (
              <View key={v.id} style={[styles.row, i > 0 && styles.line]}>
                <Pressable accessibilityRole="button" accessibilityLabel={v.name} onPress={() => router.push({ pathname: '/supplier/[id]', params: { id: v.id } })} style={({ pressed }) => [styles.name, pressed && { backgroundColor: colors.sand }]}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.strong}>{v.name}</Text>
                    <Text style={font.small}>{[s.kinds[v.kind], v.contact_person].filter(Boolean).join(' · ')}</Text>
                  </View>
                  {v.phone ? null : <ChevronRight size={18} color={colors.muted} />}
                </Pressable>
                {v.phone ? (
                  <Pressable accessibilityRole="button" accessibilityLabel={`${s.call} ${v.name}`} onPress={() => void Linking.openURL(`tel:${v.phone}`)} style={({ pressed }) => [styles.call, pressed && { backgroundColor: colors.sand }]}>
                    <Phone size={20} color={colors.ink} strokeWidth={2} />
                  </Pressable>
                ) : null}
              </View>
            ))}
          </Card>
        ) : null}
        {list.isSuccess && !shown.length ? <Notice tone="info" text={all.length ? s.noneFound : s.none} /> : null}
        {isOffice(me?.role) ? <Button kind="accent" label={s.add} onPress={() => router.push('/supplier-new')} /> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center' },
  name: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10 },
  call: { width: 48, height: 48, marginRight: 8, borderRadius: 24, alignItems: 'center', justifyContent: 'center' },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
