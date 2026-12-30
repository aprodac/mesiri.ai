import * as React from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter } from 'expo-router'
import * as DocumentPicker from 'expo-document-picker'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Camera, FileText } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { dayTyped } from '../src/lib/numbers'
import { takePhoto } from '../src/lib/photo'
import { addDocument, documentsQuery } from '../src/lib/site-ops'
import { useSite } from '../src/lib/session'
import { Field, Input } from '../src/components/FormBits'
import { BackHeader, Button, Card, Chip, Notice, Screen } from '../src/components/ui'
import { colors, font, space } from '../src/theme'

// MOB-45: a paper handed over at the site (a permit, a test report, a drawing sent on WhatsApp) kept with the project.

const OPEN = ['drawing', 'approval', 'test_report', 'handover', 'other']
/** Only the office sees these folders, so only the office is offered them. */
const OFFICE = ['contract', 'boq', 'work_order']

export default function PaperNew() {
  const { t } = useWords()
  const d = t.drawings
  const router = useRouter()
  const qc = useQueryClient()
  const { current } = useSite()
  const list = useQuery({ ...documentsQuery(current?.project.id ?? ''), enabled: !!current })
  const [file, setFile] = React.useState<{ uri: string; name: string; type: string; photo: boolean } | null>(null)
  const [title, setTitle] = React.useState('')
  const [folder, setFolder] = React.useState<string | null>(null)
  const [until, setUntil] = React.useState('')
  const [problem, setProblem] = React.useState<string | null>(null)
  const folders = list.data?.sees_restricted ? [...OPEN, ...OFFICE] : OPEN

  const photo = async () => {
    try {
      const uri = await takePhoto('camera')
      if (uri) setFile({ uri, name: 'photo.jpg', type: 'image/jpeg', photo: true })
      setProblem(null)
    } catch {
      setProblem(t.cameraDenied)
    }
  }
  const pick = async () => {
    const got = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true })
    const f = got.canceled ? undefined : got.assets[0]
    if (!f) return
    setFile({ uri: f.uri, name: f.name, type: f.mimeType ?? 'application/octet-stream', photo: false })
    setProblem(null)
  }
  const send = useMutation({
    mutationFn: () => {
      const f = file as NonNullable<typeof file>
      return addDocument(current?.project.id as string, f.photo ? { ...f, name: `${title.trim()}.jpg` } : f, title, folder, dayTyped(until))
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['documents'] })
      if (router.canGoBack()) router.back()
      else router.replace('/drawings')
    },
    onError: (e) => setProblem(e instanceof ApiError ? e.message : t.couldNotLoad),
  })
  const save = () => {
    // A photo has no name of its own to go by.
    const missing = !file ? d.sayFile : file.photo && !title.trim() ? d.sayName : until.trim() && !dayTyped(until) ? d.sayDay : null
    setProblem(missing)
    if (!missing) send.mutate()
  }
  return (
    <Screen>
      <BackHeader title={d.add} subtitle={current?.project.name} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <View style={styles.two}>
            <Button kind="secondary" label={t.takePhoto} icon={<Camera size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void photo()} style={{ flex: 1 }} />
            <Button kind="secondary" label={d.pick} icon={<FileText size={20} color={colors.ink} strokeWidth={2} />} onPress={() => void pick()} style={{ flex: 1 }} />
          </View>
          {file ? (
            <Card style={styles.file}>
              <Text style={font.strong}>{file.photo ? t.photo : file.name}</Text>
            </Card>
          ) : null}
          <Field label={file && !file.photo ? d.nameOptional : d.name}>
            <Input accessibilityLabel={d.name} value={title} onChangeText={setTitle} maxLength={200} />
          </Field>
          <Field label={d.kind}>
            <View style={styles.wrap}>
              {folders.map((f) => (
                <Chip key={f} label={d.folders[f] ?? f} selected={folder === f} onPress={() => setFolder(folder === f ? null : f)} />
              ))}
            </View>
          </Field>
          <Field label={d.until}>
            <Input accessibilityLabel={d.until} placeholder="31/12/2027" keyboardType="numbers-and-punctuation" value={until} onChangeText={setUntil} maxLength={10} />
          </Field>
        </ScrollView>
        <View style={styles.bar}>
          {problem ? <Notice text={problem} /> : null}
          <Button kind="accent" label={send.isPending ? t.sendingNow : d.keep} disabled={send.isPending} onPress={save} />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: 32, gap: space.xl },
  two: { flexDirection: 'row', gap: space.sm },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  file: { padding: 14 },
  bar: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: space.xl, gap: space.sm, borderTopWidth: 1, borderTopColor: colors.lineSoft },
})
