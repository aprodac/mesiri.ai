import * as React from 'react'
import { Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import { useLocalSearchParams, useRouter } from 'expo-router'
import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { useWords } from '../../src/lib/i18n'
import { ApiError } from '../../src/lib/api'
import { tradeName } from '../../src/lib/attendance'
import { fetchSiteDay } from '../../src/lib/mesiri'
import {
  acceptEntry,
  approveWages,
  confirmLabour,
  confirmSiteDay,
  decideBill,
  decideRequest,
  fetchAiEntry,
  fetchAiEntryPhoto,
  fetchBill,
  fetchClientBill,
  fetchLabourToPlace,
  fetchRequest,
  fetchTask,
  fetchWageSheet,
  fetchWorkLines,
  findLines,
  finishTask,
  groupKey,
  KIND_CAT,
  num,
  placeOf,
  rupees,
  seenEntry,
  sendBackEntry,
  show,
  submitClientBill,
  waitingQuery,
  type WaitingItem,
  type WorkLine,
} from '../../src/lib/approvals'
import { todayFor, useSession } from '../../src/lib/session'
import { Decision, type Choice } from '../../src/components/Decision'
import { BackHeader, Button, Card, Chip, Label, Loading, Notice, Screen, SectionHead } from '../../src/components/ui'
import { colors, family, font, radius, space } from '../../src/theme'

// MOB-24: one thing waiting: what it is, what to look at, then the decision. The facts are read from the record's own
// module as it is now, and the decision is that module's own route, so its rules and refusals are the dashboard's.

export default function Approval() {
  const { t } = useWords()
  const { me } = useSession()
  const { id } = useLocalSearchParams<{ kind: string; id: string }>()
  const list = useQuery({ ...waitingQuery, enabled: !!me })
  const found = list.data?.items.find((i) => i.id === id)
  // Held while the page is open: once decided it leaves the list, and the page still says what was decided.
  const [held, setHeld] = React.useState<WaitingItem | null>(null)
  React.useEffect(() => {
    if (found) setHeld(found)
  }, [found])
  const item = found ?? held

  if (!item) {
    return (
      <Screen>
        <BackHeader title={t.approvals} />
        <View style={styles.body}>{list.isLoading ? <Loading label={t.loading} /> : <Notice tone="info" text={list.isError ? t.couldNotLoad : t.alreadyDecided} />}</View>
      </Screen>
    )
  }
  switch (item.kind) {
    case 'site_report':
      return <SiteDay item={item} />
    case 'material_request':
      return <Request item={item} />
    case 'subcontract_bill':
      return <SubBill item={item} />
    case 'wage_sheet':
      return <Wages item={item} />
    case 'task':
      return <TaskItem item={item} />
    case 'ra_bill':
      return <ClientBillItem item={item} />
    case 'labour_split':
      return <LabourSplit item={item} />
    case 'ai_entry':
      return <Entry item={item} />
    default:
      return (
        <Page item={item} choices={[]}>
          <Notice tone="info" text={t.onComputer} />
        </Page>
      )
  }
}

/** The page every kind shares: its title, its facts, and the decision at the thumb. */
function Page({ item, facts, choices, children }: { item: WaitingItem; facts?: UseQueryResult<unknown>; choices: Choice[]; children?: React.ReactNode }) {
  const { t } = useWords()
  const where = [item.project_name, item.site_name].filter(Boolean).join(' · ')
  // Nothing is decided on figures that did not load.
  const ready = !facts || (facts.isSuccess && !!facts.data)
  return (
    <Screen>
      <BackHeader cat={KIND_CAT[item.kind]} title={t.kinds[item.kind]} subtitle={where} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <View style={{ gap: 4 }}>
            <Text style={font.title}>{item.title}</Text>
            {item.detail ? <Text style={[font.body, { color: item.urgent ? colors.warn : colors.muted }]}>{item.detail}</Text> : null}
          </View>
          {facts?.isLoading ? <Loading label={t.loading} /> : null}
          {facts?.isError ? <Notice text={facts.error instanceof ApiError ? facts.error.message : t.couldNotLoad} /> : null}
          {facts?.isSuccess && !facts.data ? <Notice tone="info" text={t.alreadyDecided} /> : null}
          {children}
        </ScrollView>
        <Decision choices={ready ? choices : []} stale={['approvals', 'approval', 'site-day', 'requests', 'tasks']} back="/approvals" />
      </KeyboardAvoidingView>
    </Screen>
  )
}

/** A line of facts: what on the left, the figure on the right. */
function Fact({ label, value, strong, first }: { label: string; value: string; strong?: boolean; first?: boolean }) {
  return (
    <View style={[styles.fact, !first && styles.line]}>
      <Text style={[strong ? font.strong : font.body, { flex: 1 }]}>{label}</Text>
      <Text style={strong ? styles.figureStrong : font.figure}>{value}</Text>
    </View>
  )
}

function SiteDay({ item }: { item: WaitingItem }) {
  const { t } = useWords()
  const facts = useQuery({ queryKey: ['approval', item.kind, item.id], queryFn: () => fetchSiteDay(item.site_id as string, item.date as string) })
  const drafts = (facts.data?.items ?? []).filter((i) => i.review === 'draft')
  const sections = [
    { id: 'labour', label: t.attendance },
    { id: 'work', label: t.workDone },
    { id: 'materials', label: t.material },
    { id: 'issues', label: t.problems },
  ] as const
  return (
    <Page item={item} facts={facts} choices={drafts.length ? [{ id: 'confirm', label: `${t.confirmAll} · ${drafts.length}`, kind: 'accent', run: () => confirmSiteDay(item.site_id as string, item.date as string) }] : []}>
      {sections.map((s) => {
        const mine = drafts.filter((d) => d.section === s.id)
        if (!mine.length) return null
        return (
          <View key={s.id} style={{ gap: space.sm }}>
            <SectionHead label={s.label} count={mine.length} />
            <Card>
              {mine.map((d, i) => (
                <View key={d.id} style={[styles.block, i > 0 && styles.line]}>
                  <Text style={font.strong}>{d.title || d.detail}</Text>
                  {d.title && d.detail ? <Text style={font.small}>{d.detail}</Text> : null}
                  {d.quantities?.length ? <Text style={font.figure}>{d.quantities.map((q) => `${show(q.quantity)} ${q.unit}${q.work_type ? ` ${q.work_type}` : ''}`).join(', ')}</Text> : null}
                </View>
              ))}
            </Card>
          </View>
        )
      })}
      {facts.isSuccess && !drafts.length ? <Notice tone="info" text={t.alreadyDecided} /> : null}
    </Page>
  )
}

function Request({ item }: { item: WaitingItem }) {
  const { t, lang } = useWords()
  const router = useRouter()
  const facts = useQuery({ queryKey: ['approval', item.kind, item.id], queryFn: () => fetchRequest(item.id) })
  const r = facts.data
  const day = (d: string) => new Date(`${d.slice(0, 10)}T12:00:00`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { day: 'numeric', month: 'short' })
  const others = [...new Set((r?.lines ?? []).flatMap((l) => l.elsewhere.map((e) => e.site_name)))].slice(0, 4)
  const can = !!r && r.may_decide && r.status === 'waiting' && !r.follows_order
  const choices: Choice[] = can
    ? [
        { id: 'rejected', label: t.dontOrder, kind: 'secondary', words: { ask: t.sayWhy, need: true, ready: [t.whyAtSite, t.whyTooMuch, t.whyNotNow] }, run: (w) => decideRequest(item.id, 'rejected', w) },
        { id: 'sent', label: t.sendFromSite, kind: 'secondary', words: { ask: t.whichSite, need: false, ready: others }, run: (w) => decideRequest(item.id, 'sent', w) },
        { id: 'ordered', label: t.markOrdered, kind: 'accent', words: { ask: t.whoFrom, need: false, ready: [] }, run: (w) => decideRequest(item.id, 'ordered', w) },
      ]
    : []
  return (
    <Page item={item} facts={facts} choices={choices}>
      {r ? (
        <>
          {r.duplicates.length ? <Notice text={t.askedAlready(r.duplicates.map((d) => [d.ref, d.requested_by_name].filter(Boolean).join(', ')).join(' · '))} /> : null}
          {r.purpose || r.needed_by ? (
            <Text style={font.body}>{[r.purpose, r.needed_by ? t.neededBy(day(r.needed_by)) : null].filter(Boolean).join(' · ')}</Text>
          ) : null}
          {r.lines.map((l) => {
            const q = (v: string) => `${show(v)} ${l.unit_name || l.unit}`
            return (
              <Card key={l.id}>
                <Fact first strong label={l.material} value={q(l.quantity)} />
                <Fact label={t.atSite} value={q(l.at_site)} />
                {num(l.on_order) ? <Fact label={t.coming} value={q(l.on_order)} /> : null}
                <Fact label={t.toBuy} value={q(l.to_buy)} />
                {l.elsewhere.map((e) => (
                  <Fact key={e.site_id} label={t.haveAt(e.site_name)} value={q(e.quantity)} />
                ))}
                {l.last_rate ? <Fact label={[t.lastPrice, l.last_rate.supplier].filter(Boolean).join(' · ')} value={`${rupees(l.last_rate.unit_cost)}${l.last_rate.unit ? ` / ${l.last_rate.unit}` : ''}`} /> : null}
              </Card>
            )
          })}
          {can ? <Text style={font.small}>{r.requested_by_name ? t.askerIsTold(r.requested_by_name) : ''}</Text> : null}
          {can ? <Button kind="secondary" label={t.place.open} onPress={() => router.push({ pathname: '/place-order', params: { request: item.id } })} /> : null}
          {can ? <Button kind="text" label={t.quotes.ask} onPress={() => router.push({ pathname: '/quote-ask', params: { request: item.id } })} /> : null}
          {r.follows_order ? <Notice tone="info" text={t.followsOrder} /> : r.status !== 'waiting' ? <Notice tone="info" text={t.alreadyDecided} /> : null}
        </>
      ) : null}
    </Page>
  )
}

function SubBill({ item }: { item: WaitingItem }) {
  const { t } = useWords()
  const facts = useQuery({ queryKey: ['approval', item.kind, item.id], queryFn: () => fetchBill(item.id) })
  const b = facts.data
  const choices: Choice[] = [
    { id: 'reject', label: t.reject, kind: 'secondary', words: { ask: t.sayWhy, need: true, ready: [t.whyNotFinished, t.whyRateWrong] }, run: (w) => decideBill(item.id, 'reject', w) },
    { id: 'approve', label: t.approve, kind: 'accent', words: { ask: t.whyFine, need: true, ready: [t.whyCheckedSite, t.whyMeasured] }, run: (w) => decideBill(item.id, 'approve', w) },
  ]
  return (
    <Page item={item} facts={facts} choices={choices}>
      {b ? (
        <>
          {b.flags.filter((f) => f.words !== item.detail).map((f, i) => (
            <Notice key={i} text={f.words} />
          ))}
          <View style={{ gap: space.sm }}>
            <SectionHead label={b.wo_ref} count={b.lines.length} />
            <Card>
              {b.lines.map((l, i) => (
                <View key={l.line_id} style={[styles.block, i > 0 && styles.line]}>
                  <View style={styles.split}>
                    <Text style={[font.strong, { flex: 1 }]}>{l.description}</Text>
                    <Text style={font.figure}>{rupees(l.amount)}</Text>
                  </View>
                  <Text style={[font.small, num(l.rate) !== num(l.agreed_rate) && { color: colors.warn }]}>
                    {`${show(l.quantity)} ${l.unit} × ₹${show(l.rate)}`}
                    {num(l.rate) !== num(l.agreed_rate) ? ` · ${t.agreedRate(`₹${show(l.agreed_rate)}`)}` : ''}
                  </Text>
                </View>
              ))}
            </Card>
          </View>
          <Card>
            <Fact first label={t.billTotal} value={rupees(b.gross)} />
            {num(b.retention_amount) ? <Fact label={t.retention} value={`− ${rupees(b.retention_amount)}`} /> : null}
            {num(b.advance_recovered) ? <Fact label={t.advanceBack} value={`− ${rupees(b.advance_recovered)}`} /> : null}
            {num(b.tds_amount) ? <Fact label="TDS" value={`− ${rupees(b.tds_amount)}`} /> : null}
            {b.net_payable != null ? <Fact strong label={t.toPay} value={rupees(b.net_payable)} /> : null}
          </Card>
          {b.net_payable == null ? <Text style={font.small}>{t.takenOffLater}</Text> : null}
        </>
      ) : null}
    </Page>
  )
}

function ClientBillItem({ item }: { item: WaitingItem }) {
  const { t } = useWords()
  const facts = useQuery({ queryKey: ['approval', item.kind, item.id], queryFn: () => fetchClientBill(item.id) })
  const b = facts.data
  const draft = b?.status === 'draft'
  const lines = (b?.lines ?? []).filter((l) => num(l.quantity) > 0)
  return (
    <Page item={item} facts={facts} choices={draft && lines.length ? [{ id: 'submit', label: t.markSent, kind: 'accent', run: () => submitClientBill(item.id) }] : []}>
      {b ? (
        <>
          {b.warnings.map((w, i) => (
            <Notice key={i} text={w.message} />
          ))}
          <View style={{ gap: space.sm }}>
            <SectionHead label={t.workDone} count={lines.length} />
            <Card>
              {lines.map((l, i) => (
                <View key={l.id} style={[styles.block, i > 0 && styles.line]}>
                  <View style={styles.split}>
                    <Text style={[font.strong, { flex: 1 }]}>{l.work}</Text>
                    <Text style={font.figure}>{rupees(l.amount)}</Text>
                  </View>
                  <Text style={[font.small, l.edited && { color: colors.warn }]}>
                    {`${show(l.quantity)} ${l.unit ?? ''} × ₹${show(l.client_rate)}`}
                    {l.edited ? ` · ${t.measuredWas(`${show(l.suggested_quantity)} ${l.unit ?? ''}`)}` : ''}
                  </Text>
                </View>
              ))}
            </Card>
          </View>
          <Card>
            <Fact first label={t.billTotal} value={rupees(b.gross)} />
            {num(b.retention) ? <Fact label={t.retention} value={`− ${rupees(b.retention)}`} /> : null}
            {num(b.advance_recovery) ? <Fact label={t.advanceBack} value={`− ${rupees(b.advance_recovery)}`} /> : null}
            {num(b.gst) ? <Fact label="GST" value={rupees(b.gst)} /> : null}
            {num(b.tds) ? <Fact label="TDS" value={`− ${rupees(b.tds)}`} /> : null}
            <Fact strong label={t.clientPays} value={rupees(b.net)} />
          </Card>
          {draft ? <Text style={font.small}>{t.sendItYourself}</Text> : <Notice tone="info" text={t.alreadyDecided} />}
        </>
      ) : null}
    </Page>
  )
}

function LabourSplit({ item }: { item: WaitingItem }) {
  const { t, lang } = useWords()
  const { me } = useSession()
  const facts = useQuery({ queryKey: ['approval', item.kind, item.id], queryFn: () => fetchLabourToPlace(item.project_id as string, todayFor(me)) })
  const groups = facts.data?.groups ?? []
  const [picked, setPicked] = React.useState<Record<string, WorkLine>>({})
  const [picking, setPicking] = React.useState<string | null>(null)
  const ready = groups.filter((g) => placeOf(g, picked[groupKey(g)]))
  const day = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { weekday: 'short', day: 'numeric', month: 'short' })
  return (
    <Page item={item} facts={facts} choices={ready.length ? [{ id: 'confirm', label: `${t.confirmAll} · ${ready.length}`, kind: 'accent', run: () => confirmLabour(item.project_id as string, ready, picked) }] : []}>
      {groups.length ? (
        <Card>
          {groups.map((g, i) => {
            const key = groupKey(g)
            const place = placeOf(g, picked[key])
            return (
              <View key={`${g.site_id}${g.date}${g.trade_key}`} style={[styles.block, i > 0 && styles.line]}>
                <View style={styles.split}>
                  <Text style={[font.strong, { flex: 1 }]}>{g.trade ? tradeName(g.trade, lang) : t.attendance}</Text>
                  <Text style={font.figure}>{`${show(g.man_days)} ${t.manDays}`}</Text>
                </View>
                <Text style={font.small}>{[g.site_name, day(g.date)].filter(Boolean).join(' · ')}</Text>
                {place ? (
                  place.map((p) => (
                    <Text key={p.line_id} style={font.body}>
                      {`→ ${p.work ?? ''}${place.length > 1 ? ` · ${show(p.man_days)}` : ''}`}
                    </Text>
                  ))
                ) : (
                  <Text style={[font.body, { color: colors.warn }]}>{t.pickLine.none}</Text>
                )}
                {picking === key ? (
                  <PickLine
                    projectId={item.project_id as string}
                    onPick={(line) => {
                      setPicked((was) => ({ ...was, [key]: line }))
                      setPicking(null)
                    }}
                  />
                ) : (
                  <View style={styles.actions}>
                    <Chip label={place ? t.pickLine.change : t.pickLine.pick} onPress={() => setPicking(key)} />
                  </View>
                )}
              </View>
            )
          })}
        </Card>
      ) : facts.isSuccess ? (
        <Notice tone="info" text={t.alreadyDecided} />
      ) : null}
    </Page>
  )
}

/** MOB-51: the BOQ's works, to say what a trade worked on. A BOQ can have hundreds: type to narrow it. */
const LINES_SHOWN = 8
function PickLine({ projectId, onPick }: { projectId: string; onPick: (line: WorkLine) => void }) {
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

function Wages({ item }: { item: WaitingItem }) {
  const { t, lang } = useWords()
  const facts = useQuery({ queryKey: ['approval', item.kind, item.id], queryFn: () => fetchWageSheet(item.id) })
  const w = facts.data
  return (
    <Page item={item} facts={facts} choices={w?.status === 'draft' ? [{ id: 'approve', label: t.approve, kind: 'accent', run: () => approveWages(item.id) }] : []}>
      {w ? (
        <>
          {num(w.totals.unpriced_man_days) ? <Notice text={t.noWageSet(show(w.totals.unpriced_man_days))} /> : null}
          <Card>
            <Fact first label={t.manDays} value={show(w.totals.man_days)} />
            {num(w.totals.advances_recovered) ? <Fact label={t.advanceBack} value={`− ${rupees(w.totals.advances_recovered)}`} /> : null}
            {num(w.totals.paid) ? <Fact label={t.paid} value={rupees(w.totals.paid)} /> : null}
            <Fact strong label={t.toPay} value={rupees(w.status === 'draft' ? w.totals.net : w.totals.due)} />
          </Card>
          <View style={{ gap: space.sm }}>
            <SectionHead label={t.byName} count={w.rows.length} />
            <Card>
              {w.rows.map((r, i) => (
                <View key={r.id} style={[styles.fact, i > 0 && styles.line]}>
                  <View style={{ flex: 1 }}>
                    <Text style={font.strong}>{r.payee_name}</Text>
                    <Text style={font.small}>
                      {[r.trades ? r.trades.split(',').map((x) => tradeName(x.trim(), lang)).join(', ') : null, `${show(r.man_days)} ${t.manDays}`].filter(Boolean).join(' · ')}
                    </Text>
                  </View>
                  <Text style={font.figure}>{rupees(r.net)}</Text>
                </View>
              ))}
            </Card>
          </View>
          <Notice tone="info" text={t.payOnComputer} />
        </>
      ) : null}
    </Page>
  )
}

function TaskItem({ item }: { item: WaitingItem }) {
  const { t } = useWords()
  const facts = useQuery({ queryKey: ['approval', item.kind, item.id], queryFn: () => fetchTask(item.id) })
  const live = !!facts.data && !['done', 'cancelled'].includes(facts.data.status)
  return (
    <Page item={item} facts={facts} choices={live ? [{ id: 'done', label: t.taskDone, kind: 'accent', run: () => finishTask(item.id) }] : []}>
      {facts.data?.notes ? <Text style={font.body}>{facts.data.notes}</Text> : null}
      {facts.data?.created_by_name ? <Label>{t.givenBy(facts.data.created_by_name)}</Label> : null}
    </Page>
  )
}

function Entry({ item }: { item: WaitingItem }) {
  const { t } = useWords()
  const facts = useQuery({ queryKey: ['approval', item.kind, item.id], queryFn: () => fetchAiEntry(item.id) })
  const e = facts.data
  const photo = useQuery({ queryKey: ['approval', item.kind, item.id, 'photo'], queryFn: () => fetchAiEntryPhoto(item.id), enabled: !!e?.has_photo })
  const choices: Choice[] = item.mine
    ? [{ id: 'seen', label: t.gotIt, kind: 'accent', run: () => seenEntry(item.id) }]
    : e?.can_decide
      ? [
          { id: 'back', label: t.sendBack, kind: 'secondary', words: { ask: t.sayWhy, need: true, ready: [] }, run: (w) => sendBackEntry(item.id, w) },
          { id: 'accept', label: t.accept, kind: 'accent', run: () => acceptEntry(item.id) },
        ]
      : []
  return (
    <Page item={item} facts={facts} choices={choices}>
      {e ? (
        <>
          {e.reason ? <Notice text={e.reason} /> : null}
          {e.flags.map((f, i) => (
            <Notice key={i} text={f} />
          ))}
          <Card>
            {e.lines.map((l, i) => (
              <Fact key={i} first={i === 0} label={l.label} value={l.value} />
            ))}
          </Card>
          {e.said ? (
            <View style={{ gap: 4 }}>
              <Label>{t.theirWords}</Label>
              <Text style={font.body}>{e.said}</Text>
            </View>
          ) : null}
          {photo.isLoading ? <Loading label={t.loading} /> : null}
          {photo.data ? <Image source={{ uri: photo.data }} accessibilityLabel={t.photo} style={styles.photo} resizeMode="contain" /> : null}
          {photo.isError ? <Notice text={t.photoNotOpened} /> : null}
        </>
      ) : null}
    </Page>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: space.lg, paddingBottom: 32, gap: space.lg },
  fact: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48, paddingHorizontal: 14, paddingVertical: 8 },
  figureStrong: { fontFamily: family.display, fontSize: 20, color: colors.ink, fontVariant: ['tabular-nums'] },
  block: { paddingHorizontal: 14, paddingVertical: 12, gap: 3 },
  split: { flexDirection: 'row', gap: space.md },
  photo: { width: '100%', height: 320, borderRadius: radius.lg, backgroundColor: colors.sand },
  line: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  pick: { minHeight: 54, justifyContent: 'center', paddingHorizontal: 14, paddingVertical: 8, borderRadius: radius.md, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.card },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  input: { minHeight: 54, borderRadius: radius.md, borderWidth: 1, borderColor: colors.field, backgroundColor: colors.card, paddingHorizontal: 14, paddingVertical: 12, fontFamily: family.body, fontSize: 16, color: colors.ink },
  footer: { padding: space.lg, paddingBottom: 24, gap: space.sm, backgroundColor: colors.ground, borderTopWidth: 1, borderTopColor: colors.line },
})
