import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../src/lib/i18n'
import { saveSupplier, supplierQueries, VENDOR_KINDS, type SupplierDetails } from '../src/lib/suppliers'
import { useSession } from '../src/lib/session'
import { Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Chip, Loading, Screen } from '../src/components/ui'
import { space } from '../src/theme'

// MOB-57: add a supplier, or put one's details right (?id=). Sent live: the server knows if the name is there already.
// Credit days, opening balance, papers and merging two stay on the dashboard.

const EMPTY: SupplierDetails = { name: '', kind: 'supplier', phone: null, contact_person: null, gstin: null, address: null }

export default function SupplierNew() {
  const { t } = useWords()
  const s = t.suppliers
  const { id } = useLocalSearchParams<{ id?: string }>()
  const { me } = useSession()
  const client = useQueryClient()
  const list = useQuery({ ...supplierQueries(me?.user_id ?? '').list, enabled: !!me && !!id })
  const now = id ? list.data?.find((x) => x.id === id) : undefined
  const [typed, setTyped] = React.useState<Partial<SupplierDetails>>({})
  const f: SupplierDetails = { ...EMPTY, ...(now ? { name: now.name, kind: now.kind, phone: now.phone, contact_person: now.contact_person, gstin: now.gstin, address: now.address } : {}), ...typed }
  const set = (what: Partial<SupplierDetails>) => setTyped((x) => ({ ...x, ...what }))
  const ready = !id || !!now

  const save = async () => {
    // An edit sends only what was changed: a change made elsewhere meanwhile is not written over.
    await saveSupplier(id, id ? (typed as SupplierDetails) : { ...f, name: f.name.trim() })
    for (const k of ['suppliers', 'money']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const check = () => (f.name.trim().length < 2 ? s.sayName : f.phone && f.phone.replace(/\D/g, '').length < 6 ? s.sayPhone : null)

  return (
    <Screen>
      <BackHeader cat="material" title={id ? s.edit : s.add} subtitle={now?.name} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {!ready ? <Loading label={t.loading} /> : null}
          {ready ? (
            <>
              <Field label={s.name}>
                <Input accessibilityLabel={s.name} value={f.name} onChangeText={(name) => set({ name })} maxLength={120} />
              </Field>
              <Field label={s.phone}>
                <Input accessibilityLabel={s.phone} keyboardType="phone-pad" value={f.phone ?? ''} onChangeText={(phone) => set({ phone })} maxLength={20} />
              </Field>
              <Field label={s.kind}>
                <View style={styles.wrap}>
                  {VENDOR_KINDS.map((k) => (
                    <Chip key={k} label={s.kinds[k]} selected={f.kind === k} onPress={() => set({ kind: k })} />
                  ))}
                </View>
              </Field>
              <Field label={s.person}>
                <Input accessibilityLabel={s.person} value={f.contact_person ?? ''} onChangeText={(contact_person) => set({ contact_person })} maxLength={80} />
              </Field>
              <Field label={s.address}>
                <Input accessibilityLabel={s.address} value={f.address ?? ''} onChangeText={(address) => set({ address })} maxLength={300} multiline />
              </Field>
              <Field label={s.gstin}>
                <Input accessibilityLabel={s.gstin} autoCapitalize="characters" autoCorrect={false} value={f.gstin ?? ''} onChangeText={(gstin) => set({ gstin })} maxLength={20} />
              </Field>
            </>
          ) : null}
        </ScrollView>
        {ready ? <SaveBar save={save} check={check} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
