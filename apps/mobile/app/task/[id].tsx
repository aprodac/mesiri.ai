import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { todayFor, useSession } from '../../src/lib/session'
import { moveTask, myTasksQuery, type Task } from '../../src/lib/work'
import { useDue } from '../../src/components/WorkRows'
import { Decision, type Choice } from '../../src/components/Decision'
import { BackHeader, Label, Loading, Notice, Screen, TimeChip } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-18: one of my tasks: start it, say what stops it, or finish it (the dashboard's own POST /tasks/{id}/status).

export default function TaskPage() {
  const { t } = useWords()
  const { me } = useSession()
  const { id } = useLocalSearchParams<{ id: string }>()
  const list = useQuery({ ...myTasksQuery, enabled: !!me })
  const found = list.data?.items.find((x) => x.id === id)
  // Held while the page is open: once done it leaves the list.
  const [held, setHeld] = React.useState<Task | null>(null)
  React.useEffect(() => {
    if (found) setHeld(found)
  }, [found])
  const task = found ?? held
  const due = useDue(todayFor(me))
  const w = t.work
  const choices: Choice[] = !found
    ? []
    : [
        ...(found.status !== 'blocked' ? [{ id: 'stuck', label: w.stuck, kind: 'secondary' as const, words: { ask: w.stuckWhy, need: true, ready: w.whyStuck }, run: (why: string) => moveTask(id, 'blocked', why) }] : []),
        ...(found.status !== 'doing' ? [{ id: 'start', label: w.start, kind: 'secondary' as const, run: () => moveTask(id, 'doing') }] : []),
        { id: 'done', label: t.taskDone, kind: 'accent', run: () => moveTask(id, 'done') },
      ]
  return (
    <Screen>
      <BackHeader cat={task?.kind === 'snag' ? 'problem' : 'work'} title={task?.kind === 'snag' ? w.snag : w.tasks} subtitle={task ? [task.ref, task.project_name, task.site_name].filter(Boolean).join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {list.isLoading ? <Loading label={t.loading} /> : null}
          {!task && !list.isLoading ? <Notice tone="info" text={list.isError ? t.couldNotLoad : t.alreadyDecided} /> : null}
          {task ? (
            <>
              <TimeChip {...due(task)} />
              <Text style={font.title}>{task.title}</Text>
              {task.status === 'blocked' && task.blocked_reason ? <Notice text={`${w.stuck}: ${task.blocked_reason}`} /> : null}
              {task.notes ? <Text style={font.body}>{task.notes}</Text> : null}
              {task.place_name ? <Label>{task.place_name}</Label> : null}
              {task.created_by_name ? <Label>{t.givenBy(task.created_by_name)}</Label> : null}
            </>
          ) : null}
        </ScrollView>
        <Decision choices={choices} stale={['tasks', 'approvals']} back="/work" />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg, alignItems: 'flex-start' } })
