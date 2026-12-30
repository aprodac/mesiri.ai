import * as React from 'react'
import { StyleSheet, Text, View } from 'react-native'
import { useWords } from '../lib/i18n'
import { ApiError } from '../lib/api'
import { buzz } from '../lib/buzz'
import { newKey } from '../lib/mesiri'
import { useOutbox } from '../lib/outbox'
import type { Task, TaskEvent } from '../lib/work'
import { colors, font, space } from '../theme'
import { Input } from './FormBits'
import { PhotoStrip } from './PhotoStrip'
import { OnePhoto } from './QualityRows'
import { Button, Card, Label, Notice } from './ui'

// MOB-37: what was said and shown on a task, and the box to answer in. An answer goes through the outbox (POST
// /tasks/{id}/comments), so it is kept with no signal and saved once.

export function TaskHistory({ events }: { events: TaskEvent[] }) {
  const { t, lang } = useWords()
  const w = t.work
  // The first line says what the page already does, unless a photo came with it.
  const shown = events.filter((e) => e.text || e.photo_url || (e.kind === 'status' && e.to_status))
  if (!shown.length) return null
  const when = (iso: string) => new Date(iso).toLocaleString(lang === 'ml' ? 'ml-IN' : 'en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
  return (
    <Card style={{ alignSelf: 'stretch' }}>
      {shown.map((e, i) => (
        <View key={e.id} style={[styles.event, i > 0 && styles.line]}>
          <Text style={font.tiny}>{[e.actor_name, when(e.created_at)].filter(Boolean).join(' · ')}</Text>
          {e.kind === 'status' && e.to_status ? <Text style={font.strong}>{w.moved[e.to_status]}</Text> : null}
          {e.text ? <Text style={font.body}>{e.text}</Text> : null}
          {e.photo_url && !e.photo_is_pdf ? <PhotoStrip photos={[{ id: e.id, url: e.photo_url, caption: e.text, parent_title: null, work_date: null }]} /> : null}
        </View>
      ))}
    </Card>
  )
}

export function TaskAnswer({ task }: { task: Task }) {
  const { t } = useWords()
  const w = t.work
  const outbox = useOutbox()
  const [words, setWords] = React.useState('')
  const [photo, setPhoto] = React.useState<string | null>(null)
  const [state, setState] = React.useState<{ busy?: boolean; wrong?: string; kept?: boolean }>({})
  const key = React.useRef(newKey())
  const ready = !!words.trim() || !!photo
  const send = async () => {
    setState({ busy: true })
    try {
      const sent = await outbox.saveRecord({
        method: 'POST',
        path: `/tasks/${task.id}/comments`,
        key: key.current,
        body: { text: words.trim() || null },
        photoUri: photo,
        photoField: 'file',
        title: `${task.ref}: ${words.trim() || t.photo}`,
        place: [task.project_name, task.site_name].filter(Boolean).join(' · '),
      })
      key.current = newKey()
      setWords('')
      setPhoto(null)
      setState({ kept: sent.status === 'queued' })
      buzz('saved')
    } catch (e) {
      setState({ wrong: e instanceof ApiError ? e.message : String(e) })
      buzz('wrong')
    }
  }
  return (
    <View style={styles.answer}>
      <Label tone="ink">{w.answer}</Label>
      <Input accessibilityLabel={w.answer} placeholder={w.answerHint} value={words} onChangeText={setWords} multiline maxLength={2000} />
      <OnePhoto label={t.takePhoto} value={photo} onChange={setPhoto} />
      {state.wrong ? <Notice text={state.wrong} /> : null}
      {state.kept ? <Notice tone="info" text={t.savedOnPhone} /> : null}
      {ready ? <Button kind="secondary" label={w.sendAnswer} disabled={state.busy} onPress={() => void send()} /> : null}
    </View>
  )
}

const styles = StyleSheet.create({
  event: { padding: space.md, gap: space.xs },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  answer: { alignSelf: 'stretch', gap: space.sm },
})
