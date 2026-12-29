import * as React from 'react'
import { StyleSheet, Text, TextInput, View } from 'react-native'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Button, Card, CategoryTile, Notice, SectionHead } from './ui'
import { formStyles } from './fields'
import { ApiError } from '../lib/api'
import { words } from '../lib/day'
import { useWords } from '../lib/i18n'
import { fetchIssues, resolveIssue, type Issue } from '../lib/mesiri'
import { colors, family, font, space } from '../theme'

// MOB-18: every problem still open at the site, whatever day it was told, and Solved (the dashboard's own route).

export function OpenProblems({ projectId, siteId }: { projectId: string; siteId: string }) {
  const { t, lang } = useWords()
  const client = useQueryClient()
  const [chosen, setChosen] = React.useState<string | null>(null)
  const [notes, setNotes] = React.useState('')
  const open = useQuery({
    queryKey: ['issues', siteId],
    queryFn: async () => {
      const [a, b] = await Promise.all([fetchIssues(projectId, siteId, 'OPEN'), fetchIssues(projectId, siteId, 'ACKNOWLEDGED')])
      return [...a.items, ...b.items].sort((x, y) => y.occurred_at.localeCompare(x.occurred_at))
    },
  })
  const solve = useMutation({
    mutationFn: (issue: Issue) => resolveIssue(issue.id, notes.trim()),
    onSuccess: () => {
      setChosen(null)
      setNotes('')
      void client.invalidateQueries({ queryKey: ['issues'] })
      void client.invalidateQueries({ queryKey: ['site-day'] })
    },
  })
  if (open.isError) return <Notice text={open.error instanceof ApiError ? open.error.message : t.couldNotLoad} />
  if (!open.data?.length) return null
  const day = (at: string) => new Date(at).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { day: 'numeric', month: 'short' })
  return (
    <View style={{ gap: space.sm }}>
      <SectionHead label={t.stillOpen} count={open.data.length} />
      <Card>
        {open.data.map((issue, i) => (
          <View key={issue.id} style={[styles.item, i > 0 && styles.line]}>
            <View style={styles.row}>
              <CategoryTile cat="problem" size={34} />
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={styles.title}>{issue.narrative || words(issue.issue_type)}</Text>
                <Text style={font.tiny}>{[words(issue.issue_type), words(issue.severity), t.since(day(issue.occurred_at))].join(' · ')}</Text>
              </View>
              {chosen === issue.id ? null : (
                <Button
                  small
                  kind="secondary"
                  label={t.solved}
                  onPress={() => {
                    setChosen(issue.id)
                    setNotes('')
                    solve.reset()
                  }}
                />
              )}
            </View>
            {chosen === issue.id ? (
              <View style={{ gap: space.sm }}>
                <TextInput accessibilityLabel={t.howSolved} placeholder={t.howSolved} placeholderTextColor={colors.faint} value={notes} onChangeText={setNotes} multiline style={[formStyles.input, formStyles.multi]} />
                {solve.isError ? <Text accessibilityRole="alert" style={{ color: colors.danger }}>{solve.error instanceof ApiError ? solve.error.message : t.couldNotLoad}</Text> : null}
                <View style={{ flexDirection: 'row', gap: space.sm }}>
                  <Button small kind="secondary" label={t.close} onPress={() => setChosen(null)} />
                  <Button small kind="primary" label={t.markSolved} busy={solve.isPending} onPress={() => solve.mutate(issue)} />
                </View>
              </View>
            ) : null}
          </View>
        ))}
      </Card>
    </View>
  )
}

const styles = StyleSheet.create({
  item: { paddingHorizontal: space.lg, paddingVertical: 10, gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 44 },
  title: { fontFamily: family.displaySemi, fontSize: 16, lineHeight: 21, letterSpacing: -0.2, color: colors.ink },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
