import * as React from 'react'
import { Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { isOffice, num, show } from '../src/lib/approvals'
import { markKind, toolsQuery } from '../src/lib/tools'
import { useSession, useSite } from '../src/lib/session'
import { BackHeader, Button, Card, Chip, Label, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-71: plates, props, pipes and tools: how many each site has and how many were lost. This site's line opens what came
// and went; sending to another site and telling a loss are the forms already there.

export default function ToolsPage() {
  const { t } = useWords()
  const k = t.tools
  const router = useRouter()
  const client = useQueryClient()
  const { me } = useSession()
  const { current } = useSite()
  const office = isOffice(me?.role)
  const list = useQuery({ ...toolsQuery(me?.user_id ?? ''), enabled: !!me })
  const items = list.data?.items ?? []
  const kinds = (list.data?.categories ?? []).filter((c) => !c.via_parent)
  const any = kinds.some((c) => c.returnable)
  const [setup, setSetup] = React.useState(false)
  const mark = useMutation({
    mutationFn: (c: { id: string; on: boolean }) => markKind(c.id, c.on),
    retry: false,
    networkMode: 'always',
    onSettled: () => client.invalidateQueries({ queryKey: ['tools'] }),
  })
  // Stays open after the first one, for the next.
  const pick = (c: { id: string; returnable: boolean }) => {
    if (mark.isPending) return
    setSetup(true)
    mark.mutate({ id: c.id, on: !c.returnable })
  }
  const choosing = office && list.isSuccess && (setup || !any)
  return (
    <Screen>
      <BackHeader cat="material" title={k.title} />
      <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void list.refetch()} />}>
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {list.isError ? <Notice text={list.error instanceof ApiError ? list.error.message : t.couldNotLoad} /> : null}
        {choosing ? (
          <View style={{ gap: space.sm }}>
            <Label tone="ink">{k.which}</Label>
            <View style={styles.wrap}>
              {kinds.map((c) => (
                <Chip key={c.id} label={c.parent_name ? `${c.parent_name} › ${c.name}` : c.name} selected={c.returnable} onPress={() => pick(c)} />
              ))}
            </View>
            {mark.isError ? <Notice text={mark.error instanceof ApiError ? mark.error.message : t.couldNotLoad} /> : null}
            {any ? <Button small kind="secondary" label={k.ready} onPress={() => setSetup(false)} style={{ alignSelf: 'flex-start' }} /> : null}
          </View>
        ) : null}
        {list.isSuccess && !items.length && (any || !office) ? <Notice tone="info" text={any ? k.none : k.notSet} /> : null}
        {items.map((x) => (
          <Card key={x.material_id}>
            <View style={styles.row}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={font.strong}>{x.name}</Text>
                {num(x.lost) ? <Text style={[font.small, { color: colors.warn }]}>{k.lost(`${show(x.lost)} ${x.unit}`)}</Text> : null}
              </View>
              <Text style={font.bigFigure}>{`${show(x.total)} ${x.unit}`}</Text>
            </View>
            {x.sites.map((s) => {
              const here = s.site_id === current?.site.id
              const held = `${num(s.held) ? show(s.held) : '0'} ${x.unit}`
              return (
                <Pressable key={s.site_id} disabled={!here} accessibilityRole={here ? 'button' : undefined} accessibilityLabel={`${x.name}, ${s.site_name ?? ''}: ${held}`} onPress={() => router.push({ pathname: '/material/[id]', params: { id: x.material_id, name: x.name } })} style={({ pressed }) => [styles.row, styles.line, pressed && { backgroundColor: colors.sand }]}>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={font.body}>{s.site_name}</Text>
                    <Text style={font.small}>{[s.project_name, here ? k.here : null].filter(Boolean).join(' · ')}</Text>
                  </View>
                  <Text style={[font.figure, num(s.held) < 0 && { color: colors.danger }]}>{held}</Text>
                  {here ? <ChevronRight size={18} color={colors.muted} /> : <View style={{ width: 18 }} />}
                </Pressable>
              )
            })}
          </Card>
        ))}
        {items.length ? <Button kind="accent" label={t.move.open} onPress={() => router.push('/move')} /> : null}
        {items.length ? <Button kind="secondary" label={k.tellLost} onPress={() => router.push({ pathname: '/form/[kind]', params: { kind: 'used', lost: '1' } })} /> : null}
        {office && any && !setup ? <Button small kind="text" label={k.which} onPress={() => setSetup(true)} style={{ alignSelf: 'flex-start' }} /> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 56, paddingHorizontal: 14, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
