import * as React from 'react'
import { KeyboardAvoidingView, Linking, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Phone } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { TRADES, tradeName } from '../../src/lib/attendance'
import { registerWorkers } from '../../src/lib/crew'
import { personQuery, savePerson } from '../../src/lib/people'
import { useSession } from '../../src/lib/session'
import { AskFirst } from '../../src/components/TakeBack'
import { Field, Input, SaveBar } from '../../src/components/FormBits'
import { BackHeader, Button, Chip, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, space } from '../../src/theme'

// MOB-64: one worker of the register: the name and trade put right, a phone number, and "they left". Sent live. The
// day's wage is not here: wages are set on the dashboard.

export default function WorkerPage() {
  const { t, lang } = useWords()
  const p = t.register
  const { id, name = '' } = useLocalSearchParams<{ id: string; name?: string }>()
  const { me } = useSession()
  const client = useQueryClient()
  const one = useQuery({ ...personQuery(id, name), enabled: !!me && !!id })
  const register = useQuery({ ...registerWorkers, enabled: !!me })
  const now = one.data
  const [typed, setTyped] = React.useState<{ name?: string; trade?: string; phone?: string }>({})
  const f = { name: now?.name ?? '', trade: now?.trade ?? null, phone: now?.phone ?? '', ...typed }
  const left = now?.status === 'inactive'
  const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase()
  const twin = typed.name?.trim() && !same(typed.name, now?.name ?? '') ? register.data?.find((w) => w.id !== id && same(w.name, typed.name as string)) : undefined
  const trades = TRADES.some((x) => x.id === now?.trade) || !now?.trade ? TRADES.map((x) => x.id) : [now.trade, ...TRADES.map((x) => x.id)]

  const fresh = () => client.invalidateQueries({ queryKey: ['workers'] })
  const save = async () => {
    await savePerson(id, { ...typed, ...(typed.name !== undefined ? { name: typed.name.trim() } : {}) })
    void fresh()
    return { status: 'answered' as const, answer: null }
  }
  const mark = async (status: 'active' | 'inactive') => {
    client.setQueryData(['workers', 'one', id], await savePerson(id, { status }))
    void fresh()
  }
  const back = useMutation({ mutationFn: () => mark('active'), retry: false, networkMode: 'always' })
  const check = () => (f.name.trim().length < 2 ? p.sayName : typed.phone && typed.phone.replace(/\D/g, '').length < 6 ? t.suppliers.sayPhone : null)

  return (
    <Screen>
      <BackHeader cat="people" title={now?.name ?? (name || p.one)} subtitle={now ? tradeName(now.trade, lang) : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {one.isLoading ? <Loading label={t.loading} /> : null}
          {one.isError ? <Notice text={one.error instanceof ApiError ? one.error.message : t.couldNotLoad} /> : null}
          {one.isSuccess && !now ? <Notice text={p.noneFound} /> : null}
          {now?.phone ? <Button kind="secondary" label={`${t.suppliers.call} ${now.phone}`} icon={<Phone size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void Linking.openURL(`tel:${now.phone}`)} /> : null}
          {now && left ? (
            <>
              <Notice tone="info" text={p.left} />
              <Button kind="accent" label={p.backToWork} onPress={() => back.mutate()} busy={back.isPending} disabled={back.isPending} />
              {back.isError ? <Notice text={back.error instanceof ApiError ? back.error.message : t.couldNotLoad} /> : null}
            </>
          ) : null}
          {now && !left ? (
            <>
              <Field label={t.suppliers.name}>
                <Input accessibilityLabel={t.suppliers.name} value={f.name} onChangeText={(x) => setTyped((y) => ({ ...y, name: x }))} maxLength={120} />
                {twin ? <Notice text={p.twin(twin.name)} /> : null}
              </Field>
              <Field label={p.trade}>
                <View style={styles.wrap}>
                  {trades.map((x) => (
                    <Chip key={x} label={tradeName(x, lang)} selected={f.trade === x} onPress={() => setTyped((y) => ({ ...y, trade: x }))} />
                  ))}
                </View>
              </Field>
              <Field label={t.suppliers.phone}>
                <Input accessibilityLabel={t.suppliers.phone} keyboardType="phone-pad" value={f.phone} onChangeText={(x) => setTyped((y) => ({ ...y, phone: x }))} maxLength={20} />
              </Field>
              {now.contractor ? (
                <View style={{ gap: 2 }}>
                  <Label>{p.team}</Label>
                  <Text style={font.body}>{now.contractor}</Text>
                </View>
              ) : null}
              <AskFirst label={p.gone} ask={p.goneAsk(now.name)} yes={p.goneYes} run={() => mark('inactive')} />
            </>
          ) : null}
        </ScrollView>
        {now && !left && Object.keys(typed).length ? <SaveBar save={save} check={check} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
