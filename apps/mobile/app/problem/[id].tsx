import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { words } from '../../src/lib/day'
import { useSite } from '../../src/lib/session'
import { openIssuesQuery, resolveIssue, type Issue } from '../../src/lib/work'
import { useShortDate } from '../../src/components/WorkRows'
import { Decision } from '../../src/components/Decision'
import { BackHeader, Label, Loading, Notice, Screen } from '../../src/components/ui'
import { font, space } from '../../src/theme'

// MOB-18: one open problem, and "Fixed" with what was done (the dashboard's own POST /progress/issues/{id}/resolve).

export default function ProblemPage() {
  const { t } = useWords()
  const date = useShortDate()
  const { id } = useLocalSearchParams<{ id: string }>()
  const { current } = useSite()
  const list = useQuery({ ...openIssuesQuery(current?.project.id ?? '', current?.site.id ?? ''), enabled: !!current })
  const found = list.data?.find((x) => x.id === id)
  const [held, setHeld] = React.useState<Issue | null>(null)
  React.useEffect(() => {
    if (found) setHeld(found)
  }, [found])
  const issue = found ?? held
  return (
    <Screen>
      <BackHeader cat="problem" title={issue ? words(issue.issue_type) : t.problems} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {list.isLoading ? <Loading label={t.loading} /> : null}
          {!issue && !list.isLoading ? <Notice tone="info" text={list.isError ? t.couldNotLoad : t.alreadyDecided} /> : null}
          {issue ? (
            <>
              <Text style={font.title}>{issue.narrative || words(issue.issue_type)}</Text>
              <Label>
                {t.severity}: {words(issue.severity)} · {t.work.since(date(issue.occurred_at))}
              </Label>
            </>
          ) : null}
        </ScrollView>
        <Decision
          choices={found ? [{ id: 'fixed', label: t.work.fixed, kind: 'accent', words: { ask: t.work.howFixed, need: false, ready: [] }, run: (what) => resolveIssue(id, what) }] : []}
          stale={['issues', 'site-day', 'schedule']}
          back="/work"
        />
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.md } })
