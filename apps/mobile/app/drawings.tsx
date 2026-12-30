import * as React from 'react'
import { Linking, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ExternalLink, Plus } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { documentLink, documentsQuery, type ProjectDocument } from '../src/lib/site-ops'
import { useSite } from '../src/lib/session'
import { Input } from '../src/components/FormBits'
import { BackHeader, Button, Card, Chip, Loading, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-21: the project's current drawings and papers. A tap opens the file in the phone's own viewer; the server
// shows only what this person may see, and only the latest revision is listed.

export default function Drawings() {
  const { t } = useWords()
  const d = t.drawings
  const router = useRouter()
  const { current } = useSite()
  const list = useQuery({ ...documentsQuery(current?.project.id ?? ''), enabled: !!current })
  const [q, setQ] = React.useState('')
  const [folder, setFolder] = React.useState<string | null>(null)
  const open = useMutation({
    mutationFn: async (id: string) => {
      const url = await documentLink(id)
      if (!url) throw new Error(d.noFile)
      await Linking.openURL(url)
    },
  })
  const docs = list.data?.documents ?? []
  const folders = [...new Set(docs.map((x) => x.folder))]
  const find = q.trim().toLowerCase()
  const words = (x: ProjectDocument) => [x.title, x.number, ...(x.sheets ?? []).flatMap((s) => [s.number, s.title])].join(' ').toLowerCase()
  // The sheets of a set that fit the search, so A-301 says which page to turn to.
  const hits = (x: ProjectDocument) => (find ? (x.sheets ?? []).filter((s) => `${s.number} ${s.title}`.toLowerCase().includes(find)).slice(0, 3) : [])
  const shown = docs.filter((x) => (!folder || x.folder === folder) && (!find || words(x).includes(find)))

  return (
    <Screen>
      <BackHeader title={d.title} subtitle={current?.project.name} />
      <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={list.isRefetching} onRefresh={() => void list.refetch()} />}>
        <Button small kind="secondary" label={d.add} icon={<Plus size={18} color={colors.ink} strokeWidth={2.4} />} onPress={() => router.push('/paper-new')} style={{ alignSelf: 'flex-start' }} />
        {list.isLoading ? <Loading label={t.loading} /> : null}
        {list.isError ? <Notice text={list.error instanceof ApiError ? list.error.message : t.couldNotLoad} /> : null}
        {list.isSuccess && !docs.length ? <Notice tone="info" text={d.none} /> : null}
        {docs.length > 5 || docs.some((x) => x.sheets?.length) ? <Input accessibilityLabel={d.search} placeholder={d.search} value={q} onChangeText={setQ} /> : null}
        {folders.length > 1 ? (
          <View style={styles.wrap}>
            {folders.map((f) => (
              <Chip key={f} label={d.folders[f] ?? f} selected={folder === f} onPress={() => setFolder(folder === f ? null : f)} />
            ))}
          </View>
        ) : null}
        {open.isError ? <Notice text={open.error instanceof Error ? open.error.message : String(open.error)} /> : null}
        {shown.length ? (
          <Card>
            {shown.map((x, i) => (
              <Pressable key={x.id} accessibilityRole="button" accessibilityLabel={`${d.open}: ${x.title}`} onPress={() => open.mutate(x.id)} style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={font.strong} numberOfLines={2}>
                    {x.title}
                  </Text>
                  <Text style={font.tiny}>{[x.number, x.revision ? `Rev ${x.revision}` : null, d.folders[x.folder] ?? x.folder].filter(Boolean).join(' · ')}</Text>
                  {hits(x).map((s) => (
                    <Text key={s.page} style={font.small}>
                      {s.number} {s.title} · {d.page(s.page)}
                    </Text>
                  ))}
                </View>
                {open.isPending && open.variables === x.id ? <Text style={font.tiny}>{t.loading}</Text> : <ExternalLink size={18} color={colors.muted} />}
              </Pressable>
            ))}
          </Card>
        ) : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 60, paddingHorizontal: space.md, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
