import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { todayFor, useSession } from '../../src/lib/session'
import { moveTask, myTasksQuery, taskQuery, type Task } from '../../src/lib/work'
import { useDue } from '../../src/components/WorkRows'
import { TaskAnswer, TaskHistory } from '../../src/components/TaskHistory'
import { Decision, type Choice } from '../../src/components/Decision'
import { BackHeader, Label, Loading, Notice, Screen, TimeChip } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-18: one of my tasks: start it, say what stops it, or finish it (the dashboard's own POST /tasks/{id}/status).
// MOB-37: with what was said on it, and a place to answer with words or a photo.

export default function TaskPage() {
  const { t } = useWords()
  const { me } = useSession()
  const { id } = useLocalSearchParams<{ id: string }>()
  const list = useQuery({ ...myTasksQuery, enabled: !!me })
  const one = useQuery({ ...taskQuery(id), enabled: !!me })
  // The list opens the page at once; the task itself says what may be done with it.
  const live = (x?: Task) => (x && x.status !== 'done' && x.status !== 'cancelled' ? x : undefined)
  const found = one.data ? (one.data.may.move ? live(one.data) : undefined) : list.data?.items.find((x) => x.id === id)
  // Held while the page is open: once done it leaves the list.
  const [held, setHeld] = React.useState<Task | null>(null)
  React.useEffect(() => {
    if (found) setHeld(found)
  }, [found])
  const task = one.data ?? found ?? held
  const due = useDue(todayFor(me))
  const w = t.work
  // MOB-38: the person who gave it follows it up: done, or not needed any more.
  const others = !!one.data && !!me && one.data.assignee_user_id !== me.user_id
  const choices: Choice[] = !found
    ? []
    : others
      ? [
          ...(one.data?.may.cancel ? [{ id: 'cancel', label: w.cancel, kind: 'secondary' as const, words: { ask: w.cancelWhy, need: false, ready: [] }, run: (why: string) => moveTask(id, 'cancelled', why) }] : []),
          { id: 'done', label: t.taskDone, kind: 'accent', run: () => moveTask(id, 'done') },
        ]
      : [
        ...(found.status !== 'blocked' ? [{ id: 'stuck', label: w.stuck, kind: 'secondary' as const, words: { ask: w.stuckWhy, need: true, ready: w.whyStuck }, run: (why: string) => moveTask(id, 'blocked', why) }] : []),
        ...(found.status !== 'doing' ? [{ id: 'start', label: w.start, kind: 'secondary' as const, run: () => moveTask(id, 'doing') }] : []),
        { id: 'done', label: t.taskDone, kind: 'accent', run: () => moveTask(id, 'done') },
      ]
  return (
    <Screen>
      <BackHeader cat={task?.kind === 'snag' ? 'problem' : 'work'} title={task?.kind === 'snag' ? w.snag : others ? t.give.task : w.tasks} subtitle={task ? [task.ref, task.project_name, task.site_name].filter(Boolean).join(' · ') : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {list.isLoading && one.isLoading ? <Loading label={t.loading} /> : null}
          {!task && !list.isLoading && !one.isLoading ? <Notice tone="info" text={list.isError || one.isError ? t.couldNotLoad : t.alreadyDecided} /> : null}
          {task ? (
            <>
              <TimeChip {...due(task)} />
              <Text style={font.title}>{task.title}</Text>
              {task.status === 'blocked' && task.blocked_reason ? <Notice text={`${w.stuck}: ${task.blocked_reason}`} /> : null}
              {task.notes ? <Text style={font.body}>{task.notes}</Text> : null}
              {task.place_name ? <Label>{task.place_name}</Label> : null}
              {others ? <Label>{task.assigned_to ? w.forWhom(task.assigned_to) : w.nobody}</Label> : null}
              {task.created_by_name ? <Label>{t.givenBy(task.created_by_name)}</Label> : null}
              {one.data ? <TaskHistory events={one.data.history} /> : null}
              {one.data?.may.comment ?? !!found ? <TaskAnswer task={task} /> : null}
            </>
          ) : null}
        </ScrollView>
        <Decision choices={choices} stale={['tasks', 'approvals']} back="/work" />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg, alignItems: 'flex-start' } })
