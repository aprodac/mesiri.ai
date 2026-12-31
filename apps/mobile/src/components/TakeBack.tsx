import * as React from 'react'
import { StyleSheet, Text, View } from 'react-native'
import { useMutation } from '@tanstack/react-query'
import { ApiError } from '../lib/api'
import { useWords } from '../lib/i18n'
import { font, space } from '../theme'
import { Button, Notice } from './ui'

// MOB-55: one quiet button that asks once before it does something with money. Live: a refusal stays on the page.
export function AskFirst({ label, ask, yes, run }: { label: string; ask: string; yes: string; run: () => Promise<unknown> }) {
  const { t } = useWords()
  const [sure, setSure] = React.useState(false)
  const go = useMutation({ mutationFn: run, retry: false, networkMode: 'always', onSuccess: () => setSure(false) })
  if (!sure)
    return (
      <Button
        small
        kind="text"
        label={label}
        onPress={() => {
          go.reset()
          setSure(true)
        }}
        style={{ alignSelf: 'flex-start' }}
      />
    )
  return (
    <View style={styles.box}>
      <Text style={font.body}>{ask}</Text>
      {go.isError ? <Notice text={go.error instanceof ApiError ? go.error.message : t.couldNotLoad} /> : null}
      <View style={styles.two}>
        <Button small kind="secondary" label={t.back} disabled={go.isPending} onPress={() => setSure(false)} />
        <Button small kind="secondary" label={yes} busy={go.isPending} disabled={go.isPending} onPress={() => go.mutate()} />
      </View>
    </View>
  )
}

const styles = StyleSheet.create({
  box: { gap: space.sm, paddingVertical: space.sm },
  two: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
