import * as React from 'react'
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native'
import { useQuery } from '@tanstack/react-query'
import { ApiError } from '../lib/api'
import { fetchWorkLines, findLines, type WorkLine } from '../lib/approvals'
import { useWords } from '../lib/i18n'
import { Loading, Notice } from './ui'
import { colors, family, font, radius, space } from '../theme'

/** MOB-51: the BOQ's works, to say what a trade worked on. A BOQ can have hundreds: type to narrow it. */
const LINES_SHOWN = 8
export function PickLine({ projectId, onPick }: { projectId: string; onPick: (line: WorkLine) => void }) {
  const { t } = useWords()
  const [typed, setTyped] = React.useState('')
  const lines = useQuery({ queryKey: ['work-lines', projectId], queryFn: () => fetchWorkLines(projectId) })
  const found = findLines(lines.data ?? [], typed)
  if (lines.isLoading) return <Loading label={t.loading} />
  if (lines.isError) return <Notice text={lines.error instanceof ApiError ? lines.error.message : t.couldNotLoad} />
  if (!lines.data?.length) return <Notice tone="info" text={t.pickLine.noBoq} />
  return (
    <View style={{ gap: space.sm, paddingTop: 6 }}>
      <TextInput accessibilityLabel={t.pickLine.search} placeholder={t.pickLine.search} placeholderTextColor={colors.faint} value={typed} onChangeText={setTyped} style={styles.input} />
      {found.slice(0, LINES_SHOWN).map((l) => (
        <Pressable key={l.id} accessibilityRole="button" onPress={() => onPick(l)} style={({ pressed }) => [styles.pick, pressed && { opacity: 0.6 }]}>
          <Text style={font.strong}>{[l.boq_code, l.work].filter(Boolean).join(' · ')}</Text>
          <Text style={font.small}>{l.section}</Text>
        </Pressable>
      ))}
      {found.length > LINES_SHOWN ? <Text style={font.small}>{t.pickLine.more(found.length - LINES_SHOWN)}</Text> : null}
      {!found.length ? <Text style={font.small}>{t.pickLine.notFound}</Text> : null}
    </View>
  )
}

const styles = StyleSheet.create({
  pick: { minHeight: 54, justifyContent: 'center', paddingHorizontal: 14, paddingVertical: 8, borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  input: { minHeight: 54, borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, paddingHorizontal: 14, paddingVertical: 12, fontFamily: family.body, fontSize: 16, color: colors.ink },
})
