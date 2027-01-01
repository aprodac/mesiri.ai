import * as React from 'react'
import { StyleSheet, View } from 'react-native'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react-native'
import { ApiError } from '../lib/api'
import { suppliersQuery } from '../lib/approvals'
import { useWords } from '../lib/i18n'
import { colors, space } from '../theme'
import { Input } from './FormBits'
import { Button, Chip, Notice } from './ui'

// MOB-62: one more supplier on a quotation already made, when the first ones do not answer.
export function AddSupplier({ already, add }: { already: string[]; add: (name: string) => Promise<unknown> }) {
  const { t } = useWords()
  const q = t.quotes
  const [open, setOpen] = React.useState(false)
  const [typed, setTyped] = React.useState('')
  const vendors = useQuery({ ...suppliersQuery, enabled: open })
  const go = useMutation({
    mutationFn: add,
    retry: false,
    networkMode: 'always',
    onSuccess: () => {
      setOpen(false)
      setTyped('')
    },
  })
  const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase()
  const find = typed.trim()
  const left = (vendors.data ?? []).filter((v) => !already.some((n) => same(n, v.name)))
  if (!open) return <Button small kind="secondary" label={q.another} icon={<Plus size={18} color={colors.ink} strokeWidth={2.2} />} onPress={() => setOpen(true)} style={{ alignSelf: 'flex-start' }} />
  return (
    <View style={{ gap: space.sm }}>
      <Input accessibilityLabel={q.another} placeholder={q.nameHint} value={typed} onChangeText={setTyped} maxLength={120} autoFocus />
      <View style={styles.wrap}>
        {left.filter((v) => !find || v.name.toLowerCase().includes(find.toLowerCase())).slice(0, 6).map((v) => (
          <Chip key={v.id} label={`+ ${v.name}`} onPress={() => go.isPending || go.mutate(v.name)} />
        ))}
      </View>
      {go.isError ? <Notice text={go.error instanceof ApiError ? go.error.message : t.couldNotLoad} /> : null}
      <View style={styles.wrap}>
        {find.length > 1 && vendors.isSuccess && !vendors.data.some((v) => same(v.name, find)) && !already.some((n) => same(n, find)) ? <Button small kind="secondary" label={q.addNew(find)} busy={go.isPending} disabled={go.isPending} onPress={() => go.mutate(find)} /> : null}
        <Button small kind="text" label={t.close} disabled={go.isPending} onPress={() => setOpen(false)} />
      </View>
    </View>
  )
}

const styles = StyleSheet.create({ wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm } })
