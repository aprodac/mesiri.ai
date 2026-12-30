import * as React from 'react'
import { StyleSheet, Text, TextInput, View } from 'react-native'
import { useRouter, type Href } from 'expo-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useWords } from '../lib/i18n'
import { buzz } from '../lib/buzz'
import { ApiError } from '../lib/api'
import { Button, Chip, Label } from './ui'
import { colors, family, radius, space } from '../theme'

// The decision at the thumb, shared by approvals (MOB-24), tasks and problems (MOB-18): one tap, or a tap and a few
// words. Never queued offline: someone else may have moved it since, so the person sees the server's own answer.

export interface Choice {
  id: string
  label: string
  kind: 'accent' | 'secondary'
  /** A few words kept with the decision: asked for in its own step. ``need``: the server refuses without them. */
  words?: { ask: string; need: boolean; ready: string[] }
  run: (words: string) => Promise<unknown>
}

export function Decision({ choices, stale, back }: { choices: Choice[]; /** The reads to load again after it. */ stale: string[]; back: Href }) {
  const { t } = useWords()
  const router = useRouter()
  const client = useQueryClient()
  const [asking, setAsking] = React.useState<Choice | null>(null)
  const [words, setWords] = React.useState('')
  const decide = useMutation({
    mutationFn: (c: Choice) => c.run(words.trim()),
    onError: () => buzz('wrong'),
    onSuccess: () => {
      buzz('saved')
      setTimeout(() => (router.canGoBack() ? router.back() : router.replace(back)), 900)
    },
    // Also after a refusal: someone else may have decided it.
    onSettled: () => {
      for (const k of stale) void client.invalidateQueries({ queryKey: [k] })
    },
  })
  const busy = decide.isPending || decide.isSuccess
  const tap = (c: Choice) => {
    decide.reset()
    setWords('')
    if (!c.words) return decide.mutate(c)
    setAsking(c)
  }
  if (!choices.length && !decide.isSuccess) return null
  return (
    <View style={styles.footer}>
      {decide.isError ? (
        <Text accessibilityRole="alert" style={{ color: colors.danger, fontSize: 15 }}>
          {decide.error instanceof ApiError ? decide.error.message : String(decide.error)}
        </Text>
      ) : null}
      {decide.isSuccess ? (
        <Button kind="accent" label={`✓ ${t.saved}`} disabled onPress={() => undefined} />
      ) : asking ? (
        <>
          <Label tone="ink">{asking.words?.ask}</Label>
          <View style={styles.wrap}>
            {asking.words?.ready.map((w) => <Chip key={w} label={w} selected={words === w} onPress={() => setWords(w)} />)}
          </View>
          <TextInput accessibilityLabel={asking.words?.ask} value={words} onChangeText={setWords} placeholder={asking.words?.ready.length ? t.orTypeIt : undefined} placeholderTextColor={colors.faint} style={styles.input} multiline />
          <View style={styles.wrap}>
            <Button kind="secondary" label={t.back} disabled={busy} onPress={() => setAsking(null)} style={{ flex: 1 }} />
            <Button kind="accent" label={asking.label} busy={decide.isPending} disabled={busy || (asking.words?.need && words.trim().length < 2)} onPress={() => decide.mutate(asking)} style={{ flex: 2 }} />
          </View>
        </>
      ) : (
        <View style={styles.wrap}>
          {choices.map((c) => (
            <Button key={c.id} kind={c.kind} label={c.label} busy={decide.isPending && decide.variables?.id === c.id} disabled={busy} onPress={() => tap(c)} style={{ flexGrow: 1 }} />
          ))}
        </View>
      )}
    </View>
  )
}

const styles = StyleSheet.create({
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  input: { minHeight: 54, borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, paddingHorizontal: 14, paddingVertical: 12, fontFamily: family.body, fontSize: 16, color: colors.ink },
  footer: { padding: space.lg, paddingBottom: 24, gap: space.sm, backgroundColor: colors.ground, borderTopWidth: 1, borderTopColor: colors.line },
})
