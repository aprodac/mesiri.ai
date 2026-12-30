import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { words } from '../../src/lib/day'
import { isOffice } from '../../src/lib/approvals'
import { useSession, useSite } from '../../src/lib/session'
import { ISSUE_TYPES, SEVERITIES } from '../../src/lib/issue-kinds'
import { correctIssue, leaveIssue, openIssuesQuery, resolveIssue, seeIssue, type Issue } from '../../src/lib/work'
import { useShortDate } from '../../src/components/WorkRows'
import { Decision, type Choice } from '../../src/components/Decision'
import { Field, Input, SaveBar } from '../../src/components/FormBits'
import { BackHeader, Button, Chip, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// WEB-98: "Correct it" changes its words, kind or how bad it is while it is open.
// MOB-39: the office can say it has seen it (it stays open), or close it unfixed with the reason.
// MOB-18: one open problem, and "Fixed" with what was done (the dashboard's own POST /progress/issues/{id}/resolve).

export default function ProblemPage() {
  const { t, lang } = useWords()
  const client = useQueryClient()
  const date = useShortDate()
  const { id } = useLocalSearchParams<{ id: string }>()
  const { current } = useSite()
  const { me } = useSession()
  const list = useQuery({ ...openIssuesQuery(current?.project.id ?? '', current?.site.id ?? ''), enabled: !!current })
  const found = list.data?.find((x) => x.id === id)
  const [held, setHeld] = React.useState<Issue | null>(null)
  React.useEffect(() => {
    if (found) setHeld(found)
  }, [found])
  const issue = found ?? held
  const [edit, setEdit] = React.useState<{ issue_type: string; severity: string; narrative: string } | null>(null)
  const saveEdit = async () => {
    await correctIssue(id, { ...edit!, narrative: edit!.narrative.trim() })
    for (const k of ['issues', 'site-day', 'schedule']) void client.invalidateQueries({ queryKey: [k] })
    return { status: 'answered' as const, answer: null }
  }
  const seen = issue?.status.toUpperCase() === 'ACKNOWLEDGED'
  const choices: Choice[] = !found
    ? []
    : [
        ...(isOffice(me?.role)
          ? [
              { id: 'leave', label: t.work.wontFix, kind: 'secondary' as const, words: { ask: t.work.whyNotFix, need: true, ready: [] }, run: (why: string) => leaveIssue(id, why) },
              ...(seen ? [] : [{ id: 'seen', label: t.work.markSeen, kind: 'secondary' as const, run: () => seeIssue(id) }]),
            ]
          : []),
        { id: 'fixed', label: t.work.fixed, kind: 'accent', words: { ask: t.work.howFixed, need: false, ready: [] }, run: (what) => resolveIssue(id, what) },
      ]
  const name = (x: { en: string; ml: string }) => (lang === 'ml' ? x.ml : x.en)
  return (
    <Screen>
      <BackHeader cat="problem" title={issue ? words(issue.issue_type) : t.problems} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {list.isLoading ? <Loading label={t.loading} /> : null}
          {!issue && !list.isLoading ? <Notice tone="info" text={list.isError ? t.couldNotLoad : t.alreadyDecided} /> : null}
          {edit ? (
            <View style={{ gap: space.xl, paddingTop: space.md }}>
              <Field label={t.whatHappened}>
                <Input accessibilityLabel={t.whatHappened} value={edit.narrative} onChangeText={(narrative) => setEdit({ ...edit, narrative })} multiline maxLength={4000} />
              </Field>
              <Field label={t.problemType}>
                <View style={styles.wrap}>
                  {ISSUE_TYPES.map((x) => (
                    <Chip key={x.id} label={name(x)} selected={edit.issue_type === x.id} onPress={() => setEdit({ ...edit, issue_type: x.id })} />
                  ))}
                </View>
              </Field>
              <Field label={t.severity}>
                <View style={styles.wrap}>
                  {SEVERITIES.map((x) => (
                    <Chip key={x.id} label={name(x)} selected={edit.severity === x.id} onPress={() => setEdit({ ...edit, severity: x.id })} />
                  ))}
                </View>
              </Field>
            </View>
          ) : issue ? (
            <>
              <Text style={font.title}>{issue.narrative || words(issue.issue_type)}</Text>
              <Label>
                {t.severity}: {words(issue.severity)} · {t.work.since(date(issue.occurred_at))}
              </Label>
              {seen ? <Label>{t.work.seen}</Label> : null}
              {found ? <Button kind="secondary" label={t.correctIt} onPress={() => setEdit({ issue_type: found.issue_type.toUpperCase(), severity: found.severity.toUpperCase(), narrative: found.narrative ?? '' })} /> : null}
            </>
          ) : null}
        </ScrollView>
        {edit ? (
          <SaveBar save={saveEdit} check={() => (edit.narrative.trim().length < 2 ? t.describeProblem : null)} />
        ) : (
        <Decision
          choices={choices}
          stale={['issues', 'site-day', 'schedule']}
          back="/work"
        />
        )}
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.md }, wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm } })
