import * as React from 'react'
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import { useRouter } from 'expo-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Minus, Plus } from 'lucide-react-native'
import { useWords } from '../src/lib/i18n'
import { ApiError } from '../src/lib/api'
import { dayRows, heads, isPerson, lastCrew, linesToSave, newRow, sameLine, tradeName, TRADES, withSaid, type AttendanceLine, type Came, type CrewRow } from '../src/lib/attendance'
import { daysBefore, recentAttendance, registerWorkers } from '../src/lib/crew'
import { newKey, type AssistantResponse, type ReadyEntry, type Worker } from '../src/lib/mesiri'
import { useOutbox } from '../src/lib/outbox'
import { todayFor, useSession, useSite } from '../src/lib/session'
import { useVoiceNote } from '../src/lib/useVoiceNote'
import { SpeakBar } from '../src/components/SpeakBar'
import { BackHeader, Button, Card, Chip, Label, Loading, MesiriPanel, Notice, Screen, SectionHead, StateMark } from '../src/components/ui'
import { colors, family, font, radius, space, TOUCH } from '../src/theme'

// MOB-16: who came today. Opens on what was told already, else on the last day's crew, so most days are one or two
// taps on − / + and Save. The rules (which report counts, what a save sends) are in src/lib/attendance.ts; it posts
// to the Labour page's own route, through the outbox like every form (MOB-07).

const PATH = '/labour/attendance'
const PEOPLE_SHOWN = 8

type From = 'told' | 'last' | 'unsent' | 'empty'

export default function Attendance() {
  const { t, lang } = useWords()
  const router = useRouter()
  const outbox = useOutbox()
  const client = useQueryClient()
  const { me } = useSession()
  const { current, loading: placesLoading } = useSite()
  const siteId = current?.site.id
  const projectId = current?.project.id
  // The day this form is for, held while it is open (a form left open over midnight still saves its own day).
  const today = todayFor(me)
  const [date, setDate] = React.useState(today)

  const past = useQuery({
    ...recentAttendance(projectId ?? '', siteId ?? '', date),
    enabled: !!siteId && !!me,
    staleTime: 0,
  })
  const register = useQuery({ ...registerWorkers, enabled: !!me })

  const [rows, setRows] = React.useState<CrewRow[] | null>(null)
  const [from, setFrom] = React.useState<From>('empty')
  const [fromDate, setFromDate] = React.useState('')
  const [corrects, setCorrects] = React.useState<string | null>(null)
  const [unsentId, setUnsentId] = React.useState<string | null>(null)
  const [touched, setTouched] = React.useState(false)

  const [entry, setEntry] = React.useState<ReadyEntry | null>(null)
  const [key, setKey] = React.useState(newKey)
  const [said, setSaid] = React.useState<string | null>(null)
  const [mesiri, setMesiri] = React.useState<string | null>(null)
  const [problem, setProblem] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState<'sent' | 'queued' | null>(null)
  const used = React.useRef<Set<string>>(new Set())

  React.useEffect(() => {
    if (rows === null) setDate(today)
  }, [today, rows])

  // Filled once, from a fresh answer (or the phone's kept copy with no signal); never under the person's fingers.
  const settled = !past.isFetching && (past.isSuccess || past.isError)
  React.useEffect(() => {
    if (rows !== null || !settled || date !== today) return
    const reports = past.data ?? []
    const told = dayRows(reports.filter((r) => r.occurred_date === date))
    setCorrects(told.corrects)
    // Saved here with no signal and still on the phone: that is the latest word, and this save takes its place.
    const unsent = [...outbox.items].reverse().find((x) => x.path === PATH && x.status === 'waiting' && x.body?.site_id === siteId && x.body?.occurred_date === date)
    if (unsent) {
      setUnsentId(unsent.id)
      // Its lines, still knowing which of them another of today's reports also says (those can't be left out).
      const held = told.rows.filter((r) => r.held)
      setRows((unsent.body?.lines as AttendanceLine[]).map(newRow).map((r) => ({ ...r, held: held.some((h) => sameLine(h.line, r.line)) })))
      setFrom('unsent')
      return
    }
    const crew = told.rows.length || past.isError ? null : lastCrew(reports, date)
    setRows(told.rows.length ? told.rows : (crew?.rows ?? []))
    setFrom(told.rows.length ? 'told' : crew ? 'last' : 'empty')
    setFromDate(crew?.date ?? '')
  }, [rows, settled, past.data, past.isError, outbox.items, siteId, date, today])

  const change = (id: string, patch: Partial<CrewRow>) => {
    setTouched(true)
    setRows((all) => (all ?? []).map((r) => (r.id === id ? { ...r, ...patch } : r)))
  }
  const add = (line: Partial<AttendanceLine>) => {
    setTouched(true)
    setProblem(null)
    setRows((all) => [...(all ?? []), newRow(line)])
  }

  // Said: the assistant's prepared attendance, as data. On the last day's crew nobody has checked yet, what was said
  // is the day; on figures told or changed here, it goes on top.
  const onAnswer = React.useCallback(
    (res: AssistantResponse) => {
      setSaid(res.transcript)
      setMesiri(null)
      const mine = [...(res.ready ?? [])].reverse().find((e) => e.tool === 'record_attendance' && !used.current.has(e.key))
      if (!mine) {
        setMesiri(res.replies.map((r) => r.text).filter(Boolean).join('\n') || null)
        setProblem(t.nothingFromVoice)
        return
      }
      used.current.add(mine.key)
      const elsewhere = (mine.body.site_id && mine.body.site_id !== siteId) || (mine.body.occurred_date && mine.body.occurred_date !== date)
      if (elsewhere) {
        setProblem(t.otherDayOrSite)
        return
      }
      const lines = (mine.body.lines as AttendanceLine[] | undefined) ?? []
      setRows((all) => withSaid(from === 'last' && !touched ? [] : (all ?? []), lines))
      setTouched(true)
      setEntry(mine)
      setKey(mine.key)
      setProblem(null)
    },
    [t, siteId, date, from, touched],
  )
  const onVoiceError = React.useCallback((m: string) => setProblem(m === 'mic' ? t.micDenied : m), [t.micDenied])
  const voice = useVoiceNote(onAnswer, onVoiceError)

  const all = rows ?? []
  const trades = all.filter((r) => !isPerson(r.line))
  const people = all.filter((r) => isPerson(r.line))
  const total = heads(all)

  const save = useMutation({
    mutationFn: async () => {
      const lines = linesToSave(all)
      const body: Record<string, unknown> = {
        ...(entry?.body ?? {}),
        project_id: projectId,
        site_id: siteId,
        occurred_date: date,
        lines,
        recorded_via: entry?.body.recorded_via ?? 'dashboard',
      }
      const replaces = corrects ?? entry?.body.corrects_report_id
      if (replaces) body.corrects_report_id = replaces
      else delete body.corrects_report_id
      if (unsentId && outbox.items.some((x) => x.id === unsentId && x.status === 'waiting')) outbox.dismiss(unsentId)
      return outbox.saveRecord({
        method: 'POST',
        path: PATH,
        body,
        key,
        removeId: entry?.remove_id,
        title: `${t.attendance}: ${t.people(total)}`,
        place: current ? `${current.project.name} · ${current.site.name}` : '',
      })
    },
    onSuccess: (sent) => {
      if (all.some((r) => r.line.worker_name && !r.line.worker_id)) void client.invalidateQueries({ queryKey: ['workers'] })
      setSaved(sent.status === 'queued' ? 'queued' : 'sent')
      if (sent.status === 'queued') setProblem(t.savedOnPhone)
      setTimeout(() => (router.canGoBack() ? router.back() : router.replace('/')), sent.status === 'queued' ? 1800 : 700)
    },
  })

  const [search, setSearch] = React.useState('')
  const [finding, setFinding] = React.useState(false)
  const [other, setOther] = React.useState<string | null>(null)
  const here = new Set(people.map((r) => r.line.worker_id))
  const q = search.trim().toLowerCase()
  // This site's own people first; the whole register when a name is typed.
  const found = (register.data ?? [])
    .filter((w) => !here.has(w.id) && (q ? w.name.toLowerCase().includes(q) : !w.site_id || w.site_id === siteId))
    .sort((a, b) => Number(b.site_id === siteId) - Number(a.site_id === siteId) || a.name.localeCompare(b.name))
    .slice(0, PEOPLE_SHOWN)
  // MOB-58: somebody not on the register: their name and trade go on today's attendance, as when they are said. The
  // server makes them a temporary worker once, by name and trade, and keeps their days; the office sets the wage.
  const [newcomer, setNewcomer] = React.useState<string | null>(null)
  const typedName = search.trim().replace(/\s+/g, ' ')
  const isNew = typedName.length > 1 && !people.some((r) => r.line.worker_name?.trim().toLowerCase() === q) && !(register.data ?? []).some((w) => w.name.trim().toLowerCase() === q)
  const addNewcomer = (trade: string) => {
    add({ worker_name: newcomer, trade })
    setNewcomer(null)
    setSearch('')
  }
  const addWorker = (w: Worker) => add({ worker_id: w.id, worker_name: w.name, trade: w.trade, contractor: w.contractor, daily_wage: w.daily_wage })

  const addOther = () => {
    const name = (other ?? '').trim()
    // The trade is stored in English letters; anything else would be saved as no trade at all.
    if (!/[a-z]/i.test(name)) return setProblem(t.tradeInEnglish)
    if (!trades.some((r) => !r.line.contractor && tradeName(r.line.trade, 'en').toLowerCase() === name.toLowerCase())) add({ trade: name })
    setOther(null)
  }

  const dayWord = (d: string) =>
    d === daysBefore(date, 1) ? t.yesterday : new Date(`${d}T12:00:00`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { weekday: 'short', day: 'numeric', month: 'short' })
  const about = (r: CrewRow) => [r.line.contractor, r.line.activity, r.held ? t.alsoToldBefore : null].filter(Boolean).join(' · ')
  const busy = save.isPending || !!saved

  return (
    <Screen>
      <BackHeader cat="people" title={t.attendance} subtitle={current ? `${current.project.name} · ${current.site.name}` : undefined} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          {rows === null ? (
            !placesLoading && !current ? <Notice tone="info" text={t.noSites} /> : <Loading label={t.loading} />
          ) : (
            <>
              <SpeakBar voice={voice} />
              {said ? (
                <View style={styles.heard}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                    <StateMark state="voice" size={16} />
                    <Label>{t.youSaid}</Label>
                  </View>
                  <Text style={font.body}>{said}</Text>
                </View>
              ) : null}
              {mesiri ? (
                <MesiriPanel>
                  <Text style={[font.body, { color: colors.blueprint }]}>{mesiri}</Text>
                </MesiriPanel>
              ) : null}
              {past.isError ? <Notice text={past.error instanceof ApiError && past.error.status === 403 ? past.error.message : t.todayUnknown} /> : null}
              {from !== 'empty' && all.length ? (
                <View style={[styles.from, from === 'last' && styles.fromLast]}>
                  <Text style={[font.body, { flex: 1 }]}>{from === 'last' ? t.startedFrom(dayWord(fromDate)) : from === 'unsent' ? t.notSentYet : t.alreadyTold}</Text>
                  {from === 'last' && !touched ? (
                    <Pressable
                      accessibilityRole="button"
                      onPress={() => {
                        setRows([])
                        setFrom('empty')
                      }}
                      style={styles.link}
                    >
                      <Text style={styles.linkText}>{t.startEmpty}</Text>
                    </Pressable>
                  ) : null}
                </View>
              ) : null}

              <View style={styles.total} accessible accessibilityLabel={`${t.onSiteToday}: ${t.people(total)}`} accessibilityLiveRegion="polite">
                <Label tone="ink">{t.onSiteToday}</Label>
                <Text style={styles.totalFigure}>{total}</Text>
              </View>

              <View style={{ gap: space.sm }}>
                <SectionHead label={t.byTrade} />
                {trades.length ? (
                  <Card>
                    {trades.map((r, i) => (
                      <View key={r.id} style={[styles.row, i > 0 && styles.line]}>
                        <View style={{ flex: 1, minWidth: 0 }}>
                          <Text style={[styles.name, r.count === 0 && { color: colors.faint }]}>{tradeName(r.line.trade, lang)}</Text>
                          {about(r) ? <Text style={font.tiny}>{about(r)}</Text> : null}
                        </View>
                        <Stepper name={tradeName(r.line.trade, lang)} value={r.count} min={r.held ? 1 : 0} onChange={(count) => change(r.id, { count, came: r.came === 'absent' ? 'present' : r.came })} />
                      </View>
                    ))}
                  </Card>
                ) : null}
                <Label>{t.addTrade}</Label>
                <View style={styles.chips}>
                  {TRADES.filter((x) => !trades.some((r) => r.line.trade?.toLowerCase() === x.id && !r.line.contractor)).map((x) => (
                    <Chip key={x.id} label={`+ ${x[lang]}`} onPress={() => add({ trade: x.id })} />
                  ))}
                  <Chip label={t.otherTrade} selected={other !== null} onPress={() => setOther(other === null ? '' : null)} />
                </View>
                {other !== null ? (
                  <View style={styles.withButton}>
                    <TextInput accessibilityLabel={t.otherTrade} autoFocus value={other} onChangeText={setOther} onSubmitEditing={addOther} placeholder={t.otherTradeHint} placeholderTextColor={colors.faint} style={styles.input} />
                    <Button label={t.add} disabled={!other.trim()} onPress={addOther} />
                  </View>
                ) : null}
              </View>

              <View style={{ gap: space.sm }}>
                <SectionHead label={t.byName} count={people.length} />
                {people.length ? (
                  <Card>
                    {people.map((r, i) => (
                      <View key={r.id} style={[styles.person, i > 0 && styles.line]}>
                        <View>
                          <Text style={[styles.name, r.came === 'absent' && { color: colors.faint }]}>{r.line.worker_name || tradeName(r.line.trade, lang)}</Text>
                          <Text style={font.tiny}>{[tradeName(r.line.trade, lang), about(r)].filter(Boolean).join(' · ')}</Text>
                        </View>
                        <CameChoice name={r.line.worker_name ?? ''} came={r.came} onChange={(came) => change(r.id, { came })} />
                      </View>
                    ))}
                  </Card>
                ) : null}
                {finding ? (
                    <View style={{ gap: space.sm }}>
                      <View style={styles.withButton}>
                        <TextInput accessibilityLabel={t.addPerson} value={search} onChangeText={(v) => { setSearch(v); setNewcomer(null) }} maxLength={80} placeholder={t.searchPerson} placeholderTextColor={colors.faint} style={styles.input} />
                        <Button kind="secondary" label={t.close} onPress={() => setFinding(false)} />
                      </View>
                      {found.length ? (
                        <Card>
                          {found.map((w, i) => (
                            <Pressable
                              key={w.id}
                              accessibilityRole="button"
                              accessibilityLabel={`${t.add} ${w.name}`}
                              onPress={() => {
                                addWorker(w)
                                setSearch('')
                              }}
                              style={({ pressed }) => [styles.row, i > 0 && styles.line, pressed && { backgroundColor: colors.sand }]}
                            >
                              <View style={{ flex: 1, minWidth: 0 }}>
                                <Text style={styles.name}>{w.name}</Text>
                                <Text style={font.tiny}>{[tradeName(w.trade, lang), w.contractor].filter(Boolean).join(' · ')}</Text>
                              </View>
                              <Plus size={20} color={colors.ink} strokeWidth={2.2} />
                            </Pressable>
                          ))}
                        </Card>
                      ) : null}
                      {newcomer ? (
                        <View style={{ gap: space.sm }}>
                          <Label tone="ink">{t.whatWork(newcomer)}</Label>
                          <View style={styles.chips}>
                            {TRADES.map((x) => (
                              <Chip key={x.id} label={x[lang]} onPress={() => addNewcomer(x.id)} />
                            ))}
                          </View>
                          <Text style={font.small}>{t.newPersonNote}</Text>
                        </View>
                      ) : isNew ? (
                        <Button kind="secondary" label={t.addNew(typedName)} icon={<Plus size={18} color={colors.ink} strokeWidth={2.2} />} onPress={() => setNewcomer(typedName)} />
                      ) : null}
                    </View>
                  ) : (
                    <Button kind="secondary" label={t.addPerson} icon={<Plus size={18} color={colors.ink} strokeWidth={2.2} />} onPress={() => setFinding(true)} />
                )}
              </View>
            </>
          )}
        </ScrollView>
        {rows !== null ? (
          <View style={styles.footer}>
            {problem ? (
              <Text accessibilityRole="alert" style={{ color: colors.warn, fontSize: 14 }}>
                {problem}
              </Text>
            ) : null}
            {save.isError ? (
              <Text accessibilityRole="alert" style={{ color: colors.danger, fontSize: 15 }}>
                {save.error instanceof ApiError ? save.error.message : String(save.error)}
              </Text>
            ) : null}
            <Button
              kind="accent"
              label={saved ? `✓ ${t.saved}` : total ? t.saveCrew(total) : t.save}
              busy={save.isPending}
              disabled={busy || voice.phase !== 'idle'}
              onPress={() => {
                if (!total) return setProblem(t.whoCame)
                setProblem(null)
                save.mutate()
              }}
            />
          </View>
        ) : null}
      </KeyboardAvoidingView>
    </Screen>
  )
}

/** − 6 +, thumb-sized; tap the figure to type it. */
function Stepper({ name, value, min, onChange }: { name: string; value: number; min: number; onChange: (n: number) => void }) {
  const { t } = useWords()
  // While typing, an empty box stays empty; leaving it goes back to the figure.
  const [typing, setTyping] = React.useState<string | null>(null)
  const set = (n: number) => onChange(Math.min(999, Math.max(min, n)))
  return (
    <View style={styles.stepper}>
      <Pressable accessibilityRole="button" accessibilityLabel={`${name}: ${t.fewer}`} disabled={value <= min} onPress={() => set(value - 1)} style={({ pressed }) => [styles.step, (pressed || value <= min) && { opacity: 0.35 }]}>
        <Minus size={20} color={colors.ink} strokeWidth={2.4} />
      </Pressable>
      <TextInput
        accessibilityLabel={name}
        value={typing ?? String(value)}
        onFocus={() => setTyping(String(value))}
        onChangeText={(text) => {
          const digits = text.replace(/\D/g, '').slice(0, 3)
          setTyping(digits)
          if (digits) set(Number(digits))
        }}
        onBlur={() => setTyping(null)}
        keyboardType="number-pad"
        selectTextOnFocus
        style={styles.stepFigure}
      />
      <Pressable accessibilityRole="button" accessibilityLabel={`${name}: ${t.oneMore}`} onPress={() => set(value + 1)} style={({ pressed }) => [styles.step, styles.stepMore, pressed && { opacity: 0.6 }]}>
        <Plus size={20} color="#fff" strokeWidth={2.4} />
      </Pressable>
    </View>
  )
}

/** Full day · Half day · Not here: one tap, the chosen one in ink. */
function CameChoice({ name, came, onChange }: { name: string; came: Came; onChange: (c: Came) => void }) {
  const { t } = useWords()
  const choices: [Came, string][] = [
    ['present', t.fullDay],
    ['half_day', t.halfDay],
    ['absent', t.notHere],
  ]
  return (
    <View style={styles.choice} accessibilityRole="radiogroup" accessibilityLabel={name}>
      {choices.map(([id, label]) => (
        <Pressable key={id} accessibilityRole="radio" accessibilityState={{ checked: came === id }} accessibilityLabel={`${name}: ${label}`} onPress={() => onChange(id)} style={[styles.choiceOne, came === id && styles.choiceOn]}>
          <Text style={[styles.choiceText, came === id && { color: '#fff' }]}>{label}</Text>
        </Pressable>
      ))}
    </View>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg },
  heard: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line, borderRadius: radius.lg, padding: space.md, gap: 4 },
  from: { flexDirection: 'row', alignItems: 'center', gap: space.md, backgroundColor: colors.blueprintPale, borderRadius: radius.md, paddingHorizontal: 14, paddingVertical: 10 },
  fromLast: { backgroundColor: colors.brandSoft },
  link: { minHeight: TOUCH, justifyContent: 'center' },
  linkText: { fontFamily: family.display, fontSize: 15, color: colors.blueprint },
  total: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  totalFigure: { fontFamily: family.display, fontSize: 44, lineHeight: 48, color: colors.ink, fontVariant: ['tabular-nums'] },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 66, paddingLeft: 14, paddingRight: space.md, paddingVertical: 8 },
  person: { gap: space.sm, paddingHorizontal: 14, paddingVertical: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  name: { fontFamily: family.display, fontSize: 18, lineHeight: 23, letterSpacing: 0.2, color: colors.ink },
  stepper: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  step: { width: TOUCH, height: TOUCH, borderRadius: radius.md, backgroundColor: colors.sand, alignItems: 'center', justifyContent: 'center' },
  stepMore: { backgroundColor: colors.solid },
  stepFigure: { width: 56, height: TOUCH, textAlign: 'center', padding: 0, fontFamily: family.display, fontSize: 26, color: colors.ink },
  choice: { flexDirection: 'row', backgroundColor: colors.sand, borderRadius: radius.md, padding: 3 },
  choiceOne: { flex: 1, minHeight: 44, borderRadius: 11, alignItems: 'center', justifyContent: 'center' },
  choiceOn: { backgroundColor: colors.solid },
  choiceText: { fontFamily: family.semi, fontSize: 14, color: colors.ink },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  withButton: { flexDirection: 'row', gap: space.sm, alignItems: 'center' },
  input: { flex: 1, minWidth: 0, minHeight: 54, borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, paddingHorizontal: 14, fontFamily: family.semi, fontSize: 17, color: colors.ink },
  footer: { padding: space.lg, paddingBottom: 24, gap: space.sm, backgroundColor: colors.ground, borderTopWidth: 1, borderTopColor: colors.line },
})
