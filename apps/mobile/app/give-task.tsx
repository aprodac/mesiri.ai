import * as React from 'react'
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { Camera, X } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { newKey } from '../src/lib/mesiri'
import { useOutbox } from '../src/lib/outbox'
import { takePhoto } from '../src/lib/photo'
import { taskOptionsQuery } from '../src/lib/work'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { Field, Input, SaveBar } from '../src/components/FormBits'
import { BackHeader, Button, Chip, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-32: give a task, or note a snag with its photo, from the site: the dashboard's own POST /tasks, through the outbox.

const DUE = ['none', 'today', 'tomorrow', 'week'] as const

export default function GiveTask() {
  const { t } = useWords()
  const g = t.give
  const outbox = useOutbox()
  const { me } = useSession()
  const { current } = useSite()
  const projectId = current?.project.id ?? ''
  const options = useQuery({ ...taskOptionsQuery(projectId), enabled: !!me && !!projectId })
  // MOB-36: a point of a check that is not OK comes here as a snag, kept with its check.
  const from = useLocalSearchParams<{ snag?: string; check?: string }>()
  const [kind, setKind] = React.useState<'task' | 'snag'>(from.snag ? 'snag' : 'task')
  const [title, setTitle] = React.useState(from.snag ?? '')
  const [who, setWho] = React.useState<string | null>(null)
  const [due, setDue] = React.useState<(typeof DUE)[number]>('none')
  const [urgent, setUrgent] = React.useState(false)
  const [photo, setPhoto] = React.useState<string | null>(null)
  const [camera, setCamera] = React.useState(false)
  const key = React.useRef(newKey())
  const people = options.data?.people ?? []
  const firms = options.data?.subcontractors ?? []

  const dueDate = () => {
    if (due === 'none') return null
    const d = new Date(`${todayFor(me)}T12:00:00Z`)
    d.setUTCDate(d.getUTCDate() + { today: 0, tomorrow: 1, week: 7 }[due])
    return d.toISOString().slice(0, 10)
  }
  const save = () =>
    outbox.saveRecord({
      method: 'POST',
      path: '/tasks',
      key: key.current,
      body: {
        project_id: projectId,
        site_id: current?.site.id,
        kind,
        ...(kind === 'snag' && from.check ? { quality_check_id: from.check } : {}),
        title: title.trim(),
        due_date: dueDate(),
        priority: urgent ? 'urgent' : 'normal',
        assignee_user_id: people.some((p) => p.id === who) ? who : null,
        assignee_vendor_id: firms.some((p) => p.id === who) ? who : null,
      },
      photoUri: photo,
      photoField: 'file',
      title: `${kind === 'snag' ? t.work.snag : g.task}: ${title.trim()}`,
      place: current ? `${current.project.name} · ${current.site.name}` : '',
    })
  const snap = async () => {
    setCamera(false)
    try {
      setPhoto((await takePhoto('camera')) ?? photo)
    } catch {
      setCamera(true)
    }
  }
  const allowed = options.data?.may_create !== false

  return (
    <Screen>
      <BackHeader cat={kind === 'snag' ? 'problem' : 'work'} title={g.title} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {!allowed ? <Notice tone="info" text={g.notAllowed} /> : null}
          <View style={styles.wrap}>
            <Chip label={g.task} selected={kind === 'task'} onPress={() => setKind('task')} />
            <Chip label={t.work.snag} selected={kind === 'snag'} onPress={() => setKind('snag')} />
          </View>
          <Field label={g.what}>
            <Input accessibilityLabel={g.what} value={title} onChangeText={setTitle} placeholder={kind === 'snag' ? g.snagHint : g.taskHint} maxLength={200} multiline />
          </Field>
          {photo ? (
            <Pressable accessibilityRole="button" accessibilityLabel={t.orders.dropPhoto} onPress={() => setPhoto(null)} style={styles.photo}>
              <Camera size={18} color={colors.done} strokeWidth={2} />
              <Text style={[font.strong, { flex: 1 }]}>{t.orders.photoTaken}</Text>
              <X size={18} color={colors.muted} />
            </Pressable>
          ) : (
            <Button kind="secondary" label={g.photo} icon={<Camera size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void snap()} />
          )}
          {camera ? <Notice text={t.cameraDenied} /> : null}
          <Field label={g.who}>
            <View style={styles.wrap}>
              {[...people, ...firms].map((p) => (
                <Chip key={p.id} label={p.id === me?.user_id ? g.me : p.name} selected={who === p.id} onPress={() => setWho(who === p.id ? null : p.id)} />
              ))}
            </View>
            {options.isError ? <Notice text={t.couldNotLoad} /> : null}
          </Field>
          <Field label={g.due}>
            <View style={styles.wrap}>
              {DUE.map((d) => (
                <Chip key={d} label={g.dues[d]} selected={due === d} onPress={() => setDue(d)} />
              ))}
            </View>
          </Field>
          <View style={styles.wrap}>
            <Chip label={g.urgent} selected={urgent} onPress={() => setUrgent(!urgent)} />
          </View>
        </ScrollView>
        {allowed ? <SaveBar save={save} check={() => (title.trim().length < 3 ? g.sayWhat : null)} /> : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  photo: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 54, paddingHorizontal: space.md, borderRadius: 14, backgroundColor: colors.doneSoft },
})
