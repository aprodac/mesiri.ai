import * as React from 'react'
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useOutbox } from '../../src/lib/outbox'
import { useWords } from '../../src/lib/i18n'
import { fetchMaterials, fetchUnits, newKey, type CatalogMaterial } from '../../src/lib/mesiri'
import { todayFor, useSession, useSite } from '../../src/lib/session'
import { ApiError } from '../../src/lib/api'
import { kept } from '../../src/lib/kept'
import { ISSUE_TYPES, SEVERITIES } from '../../src/lib/issue-kinds'
import { scheduleQuery, weekPlan } from '../../src/lib/work'
import { BackHeader, Button, Chip, Label, Screen } from '../../src/components/ui'
import { PhotoPicker } from '../../src/components/PhotoPicker'
import { colors, family, font, radius, space, TOUCH } from '../../src/theme'

// MOB-05: a form for one kind of entry, posting to the route the dashboard's own form uses.

type Kind = 'received' | 'used' | 'problem' | 'work'

const KINDS: Record<Kind, { method: string; path: string }> = {
  received: { method: 'POST', path: '/materials/inflows' },
  used: { method: 'POST', path: '/materials/outflows' },
  problem: { method: 'POST', path: '/progress/issues' },
  work: { method: 'POST', path: '/progress/activities' },
}

const str = (v: unknown) => (v === null || v === undefined ? '' : String(v))
const qty = (v: unknown) => {
  const n = Number(v)
  return v === null || v === undefined || v === '' || !Number.isFinite(n) ? '' : String(+n.toFixed(3))
}

export default function EntryForm() {
  const { t, lang } = useWords()
  const router = useRouter()
  const outbox = useOutbox()
  const { me } = useSession()
  const { current, places } = useSite()
  const params = useLocalSearchParams<{ kind: string; work?: string; unit?: string; lost?: string }>()
  const kind: Kind = params.kind === 'used' || params.kind === 'problem' || params.kind === 'work' ? params.kind : 'received'
  const spec = KINDS[kind]
  const isWork = kind === 'work'
  const isMaterial = kind === 'received' || kind === 'used'

  const materials = useQuery({ queryKey: ['materials'], queryFn: kept('materials', fetchMaterials), enabled: !!me && isMaterial, staleTime: 10 * 60_000 })
  const units = useQuery({ queryKey: ['units'], queryFn: kept('units', fetchUnits), enabled: !!me && (isMaterial || isWork), staleTime: 60 * 60_000 })

  const [key] = React.useState(newKey)
  const [problem, setProblem] = React.useState<string | null>(null)

  const [material, setMaterial] = React.useState<CatalogMaterial | null>(null)
  const [search, setSearch] = React.useState('')
  const [quantity, setQuantity] = React.useState('')
  const [unitId, setUnitId] = React.useState<string | null>(null)
  const [supplier, setSupplier] = React.useState('')
  const [workItem, setWorkItem] = React.useState('')
  const [note, setNote] = React.useState('')
  // MOB-71: gone without being used (wasted, broken, lost). The server keeps it apart from use.
  const [lost, setLost] = React.useState(params.lost === '1')
  const [issueType, setIssueType] = React.useState('OTHER')
  const [severity, setSeverity] = React.useState('MEDIUM')
  const [narrative, setNarrative] = React.useState('')
  // MOB-18: work done. Its unit is a word (the server reads "sqft", "sft"), so a plan line's own unit is kept as it is.
  const [workType, setWorkType] = React.useState(params.work ?? '')
  const [workUnit, setWorkUnit] = React.useState(params.unit ?? '')
  const [where, setWhere] = React.useState('')
  const [finished, setFinished] = React.useState(false)
  const [photos, setPhotos] = React.useState<string[]>([])

  const projectId = current?.project.id || ''
  const siteId = current?.site.id || ''
  const place = places.find((p) => p.site.id === siteId) ?? current

  // The plan's own names for the work, so what is told lands on its BOQ line.
  const schedule = useQuery({ ...scheduleQuery(projectId), enabled: isWork && !!projectId })
  const planned = weekPlan(schedule.data, siteId).flatMap((a) => a.lines).slice(0, 12)

  const save = useMutation({
    mutationFn: async () => {
      const date = todayFor(me)
      const body: Record<string, unknown> = { project_id: projectId, site_id: siteId }
      if (isMaterial) {
        Object.assign(body, {
          material_id: material?.id,
          unit_id: unitId,
          quantity: Number(quantity),
          occurred_date: date,
          notes: note.trim() || null,
        })
        if (kind === 'received') body.supplier = supplier.trim() || null
        else {
          body.work_item = (!lost && workItem.trim()) || null
          if (lost) body.movement_reason = 'WASTAGE'
        }
      } else if (isWork) {
        Object.assign(body, {
          activity_date: todayFor(me),
          work_type: workType.trim(),
          // The server needs a note or an amount: with neither, the work's own name.
          narrative: note.trim() || workType.trim(),
          place: where.trim() || null,
          finished,
          quantities: Number(quantity) > 0 ? [{ quantity: Number(quantity), unit: workUnit }] : [],
        })
      } else {
        Object.assign(body, { issue_type: issueType, severity, narrative: narrative.trim() })
      }
      // MOB-07: through the phone's outbox, so no signal keeps it to send later.
      return outbox.saveRecord({
        method: spec.method,
        path: spec.path,
        body,
        key,
        photoUris: isWork ? photos : undefined,
        title: `${title}: ${summaryLine()}`,
        place: place ? `${place.project.name} · ${place.site.name}` : '',
      })
    },
    onSuccess: (sent) => {
      if (sent.status === 'queued') setProblem(t.savedOnPhone)
      setTimeout(() => (router.canGoBack() ? router.back() : router.replace('/')), sent.status === 'queued' ? 1800 : 700)
    },
  })

  const summaryLine = () => {
    if (isWork) return [workType.trim(), Number(quantity) > 0 ? `${quantity} ${workUnit}` : null, where.trim()].filter(Boolean).join(' · ')
    if (!isMaterial) return narrative.trim()
    const unit = (units.data?.items ?? []).find((u) => u.id === unitId)?.code ?? ''
    return `${quantity} ${unit} ${material?.name ?? ''}`.replace(/\s+/g, ' ').trim()
  }

  const check = (): string | null => {
    if (isMaterial && !material) return t.pickMaterial
    if (isMaterial && !(Number(quantity) > 0)) return t.enterQuantity
    if (isWork) return !workType.trim() ? t.work.sayWhat : Number(quantity) > 0 && !workUnit ? t.work.pickUnit : quantity.trim() && !(Number(quantity) > 0) ? t.enterQuantity : null
    if (!isMaterial && !narrative.trim()) return t.describeProblem
    return null
  }

  const matches = React.useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return []
    return (materials.data?.items ?? []).filter((m) => m.name.toLowerCase().includes(q) || (m.category ?? '').toLowerCase().includes(q)).slice(0, 6)
  }, [search, materials.data])

  const title = kind === 'received' ? t.materialsIn : kind === 'used' ? (lost ? t.tools.lostTitle : t.materialsUsed) : isWork ? t.workDone : t.problems
  const unitList = units.data?.items ?? []
  const shownUnits = unitList.filter((u) => u.id === unitId || u.id === material?.default_unit_id).concat(unitList.filter((u) => u.id !== unitId && u.id !== material?.default_unit_id))

  return (
    <Screen>
      <BackHeader cat={kind === 'problem' ? 'problem' : isWork ? 'work' : 'material'} title={title} subtitle={place ? `${place.project.name} · ${place.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {isMaterial ? (
            <>
              {kind === 'used' ? (
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
                  <Chip label={t.tools.used} selected={!lost} onPress={() => setLost(false)} />
                  <Chip label={t.tools.lostTitle} selected={lost} onPress={() => setLost(true)} />
                </View>
              ) : null}
              <Field label={t.material}>
                {material ? (
                  <Pressable accessibilityRole="button" onPress={() => setMaterial(null)} style={[styles.input, styles.picked]}>
                    <Text style={styles.inputText}>{material.name}</Text>
                    <Text style={font.tiny}>✕</Text>
                  </Pressable>
                ) : (
                  <>
                    <TextInput accessibilityLabel={t.material} value={search} onChangeText={setSearch} placeholder={t.searchMaterial} placeholderTextColor={colors.faint} style={[styles.input]} />
                    {matches.map((m) => (
                      <Pressable
                        key={m.id}
                        accessibilityRole="button"
                        onPress={() => {
                          setMaterial(m)
                          setUnitId(m.default_unit_id)
                          setSearch('')
                        }}
                        style={({ pressed }) => [styles.match, pressed && { opacity: 0.7 }]}
                      >
                        <Text style={font.strong}>{m.name}</Text>
                        <Text style={font.tiny}>{[m.default_unit, m.category].filter(Boolean).join(' · ')}</Text>
                      </Pressable>
                    ))}
                  </>
                )}
              </Field>
              <Field label={t.howMuch}>
                <TextInput accessibilityLabel={t.howMuch} value={quantity} onChangeText={setQuantity} keyboardType="decimal-pad" placeholder="0" placeholderTextColor={colors.faint} style={[styles.input, styles.big]} />
              </Field>
              <Field label={t.unit}>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
                  {shownUnits.map((u) => (
                    <Chip key={u.id} label={u.code} selected={u.id === unitId} onPress={() => setUnitId(u.id)} />
                  ))}
                </ScrollView>
              </Field>
              {kind === 'received' ? (
                <Field label={t.supplier}>
                  <TextInput accessibilityLabel={t.supplier} value={supplier} onChangeText={setSupplier} style={[styles.input]} />
                </Field>
              ) : lost ? null : (
                <Field label={t.usedFor}>
                  <TextInput accessibilityLabel={t.usedFor} value={workItem} onChangeText={setWorkItem} style={[styles.input]} />
                </Field>
              )}
              <Field label={t.note}>
                <TextInput accessibilityLabel={t.note} value={note} onChangeText={setNote} multiline style={[styles.input, styles.multi]} />
              </Field>
            </>
          ) : isWork ? (
            <>
              <Field label={t.work.what}>
                <TextInput accessibilityLabel={t.work.what} value={workType} onChangeText={setWorkType} placeholder={t.work.whatHint} placeholderTextColor={colors.faint} style={[styles.input]} />
                {planned.length ? (
                  <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
                    {planned.map((l) => (
                      <Chip
                        key={l.id}
                        label={l.work}
                        selected={l.work === workType}
                        onPress={() => {
                          setWorkType(l.work)
                          setWorkUnit(l.unit)
                        }}
                      />
                    ))}
                  </ScrollView>
                ) : null}
              </Field>
              <Field label={t.howMuch}>
                <TextInput accessibilityLabel={t.howMuch} value={quantity} onChangeText={setQuantity} keyboardType="decimal-pad" placeholder="0" placeholderTextColor={colors.faint} style={[styles.input, styles.big]} />
              </Field>
              <Field label={t.unit}>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
                  {[...new Set([workUnit, ...unitList.map((u) => u.code)].filter(Boolean))].map((u) => (
                    <Chip key={u} label={u} selected={u === workUnit} onPress={() => setWorkUnit(u)} />
                  ))}
                </ScrollView>
              </Field>
              <Field label={t.work.where}>
                <TextInput accessibilityLabel={t.work.where} value={where} onChangeText={setWhere} placeholder={t.work.whereHint} placeholderTextColor={colors.faint} style={[styles.input]} />
              </Field>
              <Field label={t.work.finished}>
                <View style={styles.chips}>
                  <Chip label={t.work.stillGoing} selected={!finished} onPress={() => setFinished(false)} />
                  <Chip label={t.work.finishedThere} selected={finished} onPress={() => setFinished(true)} />
                </View>
              </Field>
              <Field label={t.photos}>
                <PhotoPicker photos={photos} onChange={setPhotos} />
              </Field>
              <Field label={t.note}>
                <TextInput accessibilityLabel={t.note} value={note} onChangeText={setNote} multiline style={[styles.input, styles.multi]} />
              </Field>
            </>
          ) : (
            <>
              <Field label={t.problemType}>
                <View style={styles.chips}>
                  {ISSUE_TYPES.map((x) => (
                    <Chip key={x.id} label={lang === 'ml' ? x.ml : x.en} selected={issueType === x.id} onPress={() => setIssueType(x.id)} />
                  ))}
                </View>
              </Field>
              <Field label={t.severity}>
                <View style={styles.chips}>
                  {SEVERITIES.map((x) => (
                    <Chip key={x.id} label={lang === 'ml' ? x.ml : x.en} selected={severity === x.id} onPress={() => setSeverity(x.id)} />
                  ))}
                </View>
              </Field>
              <Field label={t.whatHappened}>
                <TextInput accessibilityLabel={t.whatHappened} value={narrative} onChangeText={setNarrative} multiline style={[styles.input, styles.multi]} />
              </Field>
            </>
          )}
          <Text style={font.tiny}>{t.englishNote}</Text>
        </ScrollView>
        <View style={styles.footer}>
          {/* Beside Save, so it is seen however long the form is. */}
          {save.isError ? (
            <Text accessibilityRole="alert" style={{ color: colors.danger, fontSize: 15 }}>
              {save.error instanceof ApiError ? save.error.message : String(save.error)}
            </Text>
          ) : problem ? (
            <Text accessibilityRole="alert" style={{ color: colors.warn, fontSize: 15 }}>{problem}</Text>
          ) : null}
          <Button
            kind="accent"
            label={save.isSuccess ? `✓ ${t.saved}` : t.save}
            busy={save.isPending}
            disabled={save.isSuccess}
            onPress={() => {
              const wrong = check()
              if (wrong) setProblem(wrong)
              else {
                setProblem(null)
                save.mutate()
              }
            }}
          />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <View style={{ gap: 8 }}>
      <Label tone="ink">{label}</Label>
      {children}
    </View>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.xl },
  input: { minHeight: 54, borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, paddingHorizontal: 14, fontFamily: family.semi, fontSize: 17, color: colors.ink },
  inputText: { fontFamily: family.semi, fontSize: 17, color: colors.ink, flex: 1 },
  picked: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  big: { fontFamily: family.display, fontSize: 26, fontVariant: ['tabular-nums'] },
  multi: { minHeight: 88, paddingTop: 14, textAlignVertical: 'top', fontFamily: family.body },
  match: { minHeight: TOUCH + 4, justifyContent: 'center', paddingHorizontal: 14, paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.lineSoft, backgroundColor: colors.card },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  footer: { padding: space.lg, paddingBottom: 24, gap: space.sm, backgroundColor: colors.ground, borderTopWidth: 1, borderTopColor: colors.line },
})
