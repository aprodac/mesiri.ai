import * as React from 'react'
import { Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { MessageSquarePlus } from 'lucide-react-native'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { newKey } from '../../src/lib/mesiri'
import { useOutbox } from '../../src/lib/outbox'
import { useSession, useSite } from '../../src/lib/session'
import { answerPath, checkQuery, passCheck, removeCheck, withWaiting, type Answer, type Point } from '../../src/lib/quality'
import { OnePhoto } from '../../src/components/QualityRows'
import { useShortDate } from '../../src/components/WorkRows'
import { Decision, type Choice } from '../../src/components/Decision'
import { Input } from '../../src/components/FormBits'
import { BackHeader, Button, Card, Chip, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { colors, font, radius, space } from '../../src/theme'

// MOB-36: one check, point by point: OK and "does not apply" are one tap; not OK asks what is wrong, with a photo.
// Each answer is saved as it is given (kept on the phone with no signal). Passing it locks it.

const ANSWERS: Answer[] = ['ok', 'not_ok', 'na']

export default function CheckPage() {
  const { t } = useWords()
  const q = t.quality
  const router = useRouter()
  const outbox = useOutbox()
  const date = useShortDate()
  const { me } = useSession()
  const { current } = useSite()
  const { id } = useLocalSearchParams<{ id: string }>()
  const read = useQuery({ ...checkQuery(id), enabled: !!me })
  const check = read.data ? withWaiting(read.data, outbox.items) : null
  const waiting = check?.items.some((p) => p.waiting) ?? false
  const [open, setOpen] = React.useState<{ n: number; answer: Answer; note: string; photo: string | null } | null>(null)
  const [wrong, setWrong] = React.useState<{ n: number; text: string } | null>(null)

  const send = async (p: Point, answer: Answer, more?: { note: string; photo: string | null }) => {
    setWrong(null)
    setOpen(null)
    try {
      await outbox.saveRecord({
        method: 'POST',
        path: answerPath(id, p.n),
        key: newKey(),
        body: { answer, ...(more ? { note: more.note.trim() || null } : {}) },
        photoUri: more?.photo,
        photoField: 'file',
        inOrder: true,
        title: `${check?.ref}: ${p.text}: ${q.answers[answer]}`,
        place: current ? `${current.project.name} · ${current.site.name}` : '',
      })
    } catch (e) {
      setWrong({ n: p.n, text: e instanceof ApiError ? e.message : String(e) })
      void read.refetch()
    }
  }
  const edit = (p: Point, answer: Answer) => setOpen({ n: p.n, answer, note: p.note ?? '', photo: null })

  const may = !!check?.may.write
  const choices: Choice[] = []
  if (check && may && !waiting) {
    if (check.may.delete && check.left === check.points) choices.push({ id: 'remove', label: q.remove, kind: 'secondary', run: () => removeCheck(id) })
    if (check.points > 0 && !check.left && !check.not_ok) choices.push({ id: 'pass', label: q.pass, kind: 'accent', run: () => passCheck(id) })
  }
  return (
    <Screen>
      <BackHeader cat="work" title={check?.title ?? q.title} subtitle={check ? [check.ref, check.place_name].filter(Boolean).join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {read.isLoading ? <Loading label={t.loading} /> : null}
          {read.isError && !check ? <Notice text={read.error instanceof ApiError ? read.error.message : t.couldNotLoad} /> : null}
          {check?.passed_at ? <Notice tone="info" text={q.passedBy(check.passed_by_name ?? '', date(check.passed_at))} /> : null}
          {check && !check.passed_at ? <Label tone="ink">{[check.left ? q.left(check.left) : null, check.not_ok ? q.notOkCount(check.not_ok) : null].filter(Boolean).join(' · ') || q.ready}</Label> : null}
          {waiting ? <Notice tone="info" text={q.onPhone} /> : null}
          {check?.items.map((p) => (
            <Card key={p.n} style={{ ...styles.point, ...(p.answer === 'not_ok' ? { borderColor: colors.danger } : {}) }}>
              <Text style={font.strong}>{p.text}</Text>
              {may ? (
                <View style={styles.wrap}>
                  {ANSWERS.map((a) => (
                    <Chip key={a} label={q.answers[a]} selected={(open?.n === p.n ? open.answer : p.answer) === a} onPress={() => (a === 'not_ok' ? edit(p, a) : void send(p, a))} />
                  ))}
                  {p.answer && open?.n !== p.n ? (
                    <Pressable accessibilityRole="button" accessibilityLabel={`${p.text}: ${q.addNote}`} onPress={() => edit(p, p.answer as Answer)} style={({ pressed }) => [styles.more, pressed && { backgroundColor: colors.sand }]}>
                      <MessageSquarePlus size={20} color={colors.inkSoft} strokeWidth={1.9} />
                    </Pressable>
                  ) : null}
                </View>
              ) : (
                <Label tone="ink">{p.answer ? q.answers[p.answer] : '—'}</Label>
              )}
              {wrong?.n === p.n ? <Notice text={wrong.text} /> : null}
              {open?.n === p.n ? (
                <>
                  <Input accessibilityLabel={open.answer === 'not_ok' ? q.whatWrong : t.note} placeholder={open.answer === 'not_ok' ? q.whatWrong : t.note} value={open.note} onChangeText={(note) => setOpen({ ...open, note })} multiline maxLength={500} />
                  <OnePhoto label={t.give.photo} value={open.photo} onChange={(photo) => setOpen({ ...open, photo })} />
                  <View style={styles.wrap}>
                    <Button kind="secondary" label={t.back} onPress={() => setOpen(null)} style={{ flex: 1 }} />
                    <Button kind="accent" label={t.save} onPress={() => void send(p, open.answer, open)} style={{ flex: 2 }} />
                  </View>
                </>
              ) : (
                <>
                  {p.note ? <Text style={font.body}>{p.note}</Text> : null}
                  {p.photo_url && !p.photo_is_pdf ? <Image source={{ uri: p.photo_url }} accessibilityLabel={t.photo} style={styles.photo} resizeMode="cover" /> : null}
                  {p.was_not_ok && p.answer !== 'not_ok' ? <Text style={font.tiny}>{q.wasNotOk}</Text> : null}
                  {p.answer === 'not_ok' && may ? <Button kind="secondary" label={q.makeSnag} onPress={() => router.push({ pathname: '/give-task', params: { snag: p.note ? `${p.text}: ${p.note}`.slice(0, 200) : p.text, check: id } })} /> : null}
                </>
              )}
            </Card>
          ))}
        </ScrollView>
        {open ? null : <Decision choices={choices} stale={['quality']} back="/quality" />}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.md },
  point: { padding: space.md, gap: space.md },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, alignItems: 'center' },
  more: { width: 44, height: 44, borderRadius: 22, alignItems: 'center', justifyContent: 'center', marginLeft: 'auto' },
  photo: { width: '100%', height: 180, borderRadius: radius.md, backgroundColor: colors.sand },
})
