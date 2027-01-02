import * as React from 'react'
import { ActivityIndicator, Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQueryClient } from '@tanstack/react-query'
import { Camera, Images, Send } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { useOutbox, type Sent } from '../src/lib/outbox'
import { sendTap, type AssistantReply, type AssistantResponse } from '../src/lib/mesiri'
import { takePhoto } from '../src/lib/photo'
import { useSite } from '../src/lib/session'
import { BackHeader, Button, MesiriPanel, Notice, Screen } from '../src/components/ui'
import { colors, family, font, radius, space } from '../src/theme'

// MOB-17, MOB-72: a photo of the site, a bill or a delivery slip. Mesiri reads it and shows what it will save, with
// buttons; nothing is saved before the person taps one. A short line can be typed back when it asks something.

interface Turn {
  id: number
  said: string | null
  photoUri?: string
  replies: AssistantReply[]
  pending: boolean
  error?: string
  chose?: string
  /** MOB-07: kept on the phone (no signal); its answer comes on Today. */
  queued?: boolean
}

export default function PhotoPage() {
  const { t } = useWords()
  const client = useQueryClient()
  const outbox = useOutbox()
  const { current } = useSite()
  const params = useLocalSearchParams<{ from?: string; answer?: string }>()
  const place = current ? `${current.project.name} · ${current.site.name}` : ''
  const [turns, setTurns] = React.useState<Turn[]>([])
  const [draft, setDraft] = React.useState('')
  const [notice, setNotice] = React.useState<string | null>(null)
  const nextId = React.useRef(1)
  const scroll = React.useRef<ScrollView>(null)
  const busy = turns.some((x) => x.pending)

  const run = async (turn: Pick<Turn, 'said' | 'photoUri'>, call: () => Promise<AssistantResponse | Sent>) => {
    const id = nextId.current++
    const set = (change: Partial<Turn>) => setTurns((old) => old.map((x) => (x.id === id ? { ...x, pending: false, ...change } : x)))
    setTurns((old) => [...old, { ...turn, id, replies: [], pending: true }])
    try {
      const got = await call()
      if ('status' in got && got.status === 'queued') return set({ queued: true })
      const res = 'status' in got ? got.answer : got
      set({ replies: res?.replies ?? [] })
      for (const key of ['site-day', 'photos', 'stock', 'requests', 'expenses']) void client.invalidateQueries({ queryKey: [key] })
    } catch (e) {
      set({ error: e instanceof ApiError ? e.message : String(e) })
    } finally {
      setTimeout(() => scroll.current?.scrollToEnd({ animated: true }), 50)
    }
  }

  const photo = async (from: 'camera' | 'library') => {
    setNotice(null)
    let uri: string | null
    try {
      uri = await takePhoto(from)
    } catch {
      return setNotice(t.cameraDenied)
    }
    if (uri) await run({ said: null, photoUri: uri }, () => outbox.sendPhoto(uri, '', place))
  }

  // Opened with the camera or the phone's photos; or from Today, on the answer to one sent later (MOB-07).
  React.useEffect(() => {
    if (params.answer) {
      const item = outbox.take(params.answer)
      if (item?.answer) setTurns([{ id: nextId.current++, said: item.text || null, replies: item.answer.replies, pending: false }])
    } else if (params.from) void photo(params.from === 'library' ? 'library' : 'camera')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const tap = (turnId: number, id: string, title: string) => {
    setTurns((old) => old.map((x) => (x.id === turnId ? { ...x, chose: title } : x)))
    void run({ said: title }, () => sendTap(id))
  }
  const send = () => {
    const text = draft.trim()
    if (!text) return
    setDraft('')
    void run({ said: text }, () => outbox.sendText(text, place))
  }
  const asked = turns.some((x) => x.replies.length)

  return (
    <Screen>
      <BackHeader cat="photo" title={t.photo} subtitle={place || undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView ref={scroll} contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {turns.map((turn) => (
            <View key={turn.id} style={{ gap: space.md }}>
              {turn.photoUri ? <Image source={{ uri: turn.photoUri }} style={styles.photo} accessibilityLabel={t.photo} /> : null}
              {turn.said ? <Text style={styles.said}>{turn.said}</Text> : null}
              {turn.pending ? (
                <View style={styles.wait}>
                  <ActivityIndicator color={colors.ink} />
                  <Text style={font.body}>{t.thinking}</Text>
                </View>
              ) : null}
              {turn.queued ? <Notice tone="info" text={t.keptOnPhone} /> : null}
              {turn.error ? <Notice text={turn.error} /> : null}
              {turn.replies.map((reply, i) => (
                <MesiriPanel key={i}>
                  <Text style={font.body}>{reply.text}</Text>
                  {[...reply.buttons, ...reply.list_rows].map((o, k) => (
                    <Button
                      key={o.id}
                      kind={k === 0 && reply.type === 'buttons' ? 'accent' : 'secondary'}
                      label={`${turn.chose === o.title ? '✓ ' : ''}${o.title}`}
                      disabled={!!turn.chose || busy}
                      onPress={() => tap(turn.id, o.id, o.title)}
                    />
                  ))}
                </MesiriPanel>
              ))}
            </View>
          ))}
          {notice ? <Notice text={notice} /> : null}
          {turns.length ? null : <Text style={font.body}>{t.photoHelp}</Text>}
          {busy ? null : (
            <View style={{ gap: space.sm }}>
              <Button kind={asked ? 'secondary' : 'accent'} label={turns.length ? t.anotherPhoto : t.takePhoto} icon={<Camera size={22} color={asked ? colors.ink : colors.onBrand} strokeWidth={2} />} onPress={() => void photo('camera')} />
              <Button kind="secondary" label={t.fromPhone} icon={<Images size={22} color={colors.ink} strokeWidth={2} />} onPress={() => void photo('library')} />
            </View>
          )}
        </ScrollView>
        {asked ? (
          <View style={styles.footer}>
            <TextInput accessibilityLabel={t.typeHere} value={draft} onChangeText={setDraft} placeholder={t.typeHere} placeholderTextColor={colors.faint} multiline style={styles.input} />
            <Pressable accessibilityRole="button" accessibilityLabel={t.send} onPress={send} disabled={!draft.trim() || busy} style={[styles.send, (!draft.trim() || busy) && { opacity: 0.4 }]}>
              <Send size={20} color="#fff" />
            </Pressable>
          </View>
        ) : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg },
  photo: { width: '100%', height: 260, borderRadius: radius.lg, backgroundColor: colors.sand },
  said: { fontFamily: family.semi, fontSize: 16, lineHeight: 23, color: '#fff', backgroundColor: colors.solid, alignSelf: 'flex-end', maxWidth: '85%', borderRadius: radius.lg, overflow: 'hidden', paddingHorizontal: 14, paddingVertical: 10 },
  wait: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  footer: { flexDirection: 'row', alignItems: 'flex-end', gap: space.sm, padding: space.md, borderTopWidth: 1, borderTopColor: colors.line },
  input: { flex: 1, minHeight: 52, maxHeight: 130, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, color: colors.ink, fontFamily: family.body, fontSize: 17, paddingHorizontal: 14, paddingVertical: 13 },
  send: { width: 52, height: 52, borderRadius: 26, backgroundColor: colors.solid, alignItems: 'center', justifyContent: 'center' },
})
