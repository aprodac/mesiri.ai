import * as React from 'react'
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useQuery } from '@tanstack/react-query'
import { Camera, X } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { newKey } from '../src/lib/mesiri'
import { useOutbox } from '../src/lib/outbox'
import { takePhoto } from '../src/lib/photo'
import { expenseCategoriesQuery } from '../src/lib/site-ops'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { digits, Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Button, Chip, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-21: money spent at the site, with its bill. The dashboard's own expense (POST /expenses, then the photo to
// /expenses/{id}/attachments), through the outbox. "I paid" is owed back to the person; accounts pay the rest.

export default function ExpensePage() {
  const { t } = useWords()
  const e = t.expense
  const outbox = useOutbox()
  const { me } = useSession()
  const { current } = useSite()
  const categories = useQuery({ ...expenseCategoriesQuery, enabled: !!me })
  const [amount, setAmount] = React.useState('')
  const [what, setWhat] = React.useState('')
  const [shop, setShop] = React.useState('')
  const [category, setCategory] = React.useState<string | null>(null)
  const [mine, setMine] = React.useState<boolean | null>(null)
  const [photo, setPhoto] = React.useState<string | null>(null)
  const [camera, setCamera] = React.useState(false)
  const key = React.useRef(newKey())

  const save = () =>
    outbox.saveRecord({
      method: 'POST',
      path: '/expenses',
      key: key.current,
      body: {
        project_id: current?.project.id,
        site_id: current?.site.id,
        amount,
        occurred_date: todayFor(me),
        category_id: category,
        vendor_text: shop.trim() || null,
        description: what.trim(),
        paid_from_own_pocket: mine === true,
      },
      photoUri: photo,
      photoTo: '/expenses/{id}/attachments',
      title: `₹${amount} ${what.trim()}`,
      place: current ? `${current.project.name} · ${current.site.name}` : '',
    })
  const check = () => (!(Number(amount) > 0) ? e.sayAmount : what.trim().length < 2 ? e.sayWhat : mine === null ? e.sayWho : null)
  const snap = async () => {
    setCamera(false)
    try {
      setPhoto((await takePhoto('camera')) ?? photo)
    } catch {
      setCamera(true)
    }
  }

  return (
    <Screen>
      <BackHeader cat="money" title={e.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <Field label={e.amount}>
            <Input accessibilityLabel={e.amount} keyboardType="decimal-pad" value={amount} onChangeText={(v) => setAmount(digits(v))} placeholder="₹" style={styles.amount} />
          </Field>
          <Field label={e.what}>
            <Input accessibilityLabel={e.what} value={what} onChangeText={setWhat} placeholder={e.whatHint} maxLength={300} />
          </Field>
          <Field label={e.who}>
            <View style={styles.wrap}>
              <Chip label={e.iPaid} selected={mine === true} onPress={() => setMine(true)} />
              <Chip label={e.notPaid} selected={mine === false} onPress={() => setMine(false)} />
            </View>
          </Field>
          {photo ? (
            <Pressable accessibilityRole="button" accessibilityLabel={t.orders.dropPhoto} onPress={() => setPhoto(null)} style={styles.photo}>
              <Camera size={18} color={colors.done} strokeWidth={2} />
              <Text style={[font.strong, { flex: 1 }]}>{t.orders.photoTaken}</Text>
              <X size={18} color={colors.muted} />
            </Pressable>
          ) : (
            <Button kind="secondary" label={e.photo} icon={<Camera size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void snap()} />
          )}
          {camera ? <Notice text={t.cameraDenied} /> : null}
          <Field label={e.shop}>
            <Input accessibilityLabel={e.shop} value={shop} onChangeText={setShop} maxLength={120} />
          </Field>
          {categories.data?.length ? (
            <Field label={e.kind}>
              <View style={styles.wrap}>
                {categories.data.map((c) => (
                  <Chip key={c.id} label={c.name} selected={category === c.id} onPress={() => setCategory(category === c.id ? null : c.id)} />
                ))}
              </View>
            </Field>
          ) : null}
        </ScrollView>
        <SaveBar save={save} check={check} />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  amount: { fontSize: 28 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  photo: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 54, paddingHorizontal: space.md, borderRadius: 14, backgroundColor: colors.doneSoft },
})
