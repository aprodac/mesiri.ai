import * as React from 'react'
import { Image, StyleSheet, Text, TextInput, View } from 'react-native'
import { useWords } from '../lib/i18n'
import { far, type PersonDay, type Shift, type Spell, type Where } from '../lib/duty'
import { useClock } from '../lib/time'
import { colors, family, font, radius, space } from '../theme'
import { Button, Card, SectionHead, StateMark, type State } from './ui'

// MOB-26: one person's day between check-in and check-out. The engineer sees exactly what the office sees; only they
// can say why they were out.

const MARK: Record<Where, State> = { site: 'done', away: 'warn', unknown: 'question' }

export function useDuration(): (minutes: number) => string {
  const { t } = useWords()
  return (m) => t.duty.hm(Math.floor(m / 60), m % 60)
}

export function DutyDay({ day, onReason }: { day: PersonDay; onReason?: (shift: Shift, from: string, reason: string) => Promise<unknown> }) {
  const { t } = useWords()
  const clock = useClock()
  return (
    <>
      {day.shifts.map((s) => (
        <ShiftCard key={s.id} shift={s} onReason={onReason} />
      ))}
      {day.sent_off_duty.length ? (
        <View style={{ gap: space.sm }}>
          <SectionHead label={t.duty.sentOff} count={day.sent_off_duty.length} />
          <Card style={styles.pad}>
            {day.sent_off_duty.map((u) => (
              <Text key={u.at} style={font.body}>
                {clock(u.at)} · {u.what}
              </Text>
            ))}
          </Card>
        </View>
      ) : null}
    </>
  )
}

function ShiftCard({ shift, onReason }: { shift: Shift; onReason?: (shift: Shift, from: string, reason: string) => Promise<unknown> }) {
  const { t } = useWords()
  const clock = useClock()
  const long = useDuration()
  return (
    <View style={{ gap: space.sm }}>
      <SectionHead label={`${shift.project_name} · ${shift.site_name}`} />
      <Card style={styles.pad}>
        <View style={styles.top}>
          <View style={{ flex: 1, gap: 2 }}>
            <Text style={styles.figure}>{long(shift.site_minutes)}</Text>
            <Text style={font.small}>
              {t.duty.atSiteFor} {t.duty.of(long(shift.minutes))}
            </Text>
            <Text style={styles.mono}>
              {t.duty.in} {clock(shift.started_at)}
              {shift.ended_at ? ` · ${t.duty.out} ${clock(shift.ended_at)}` : ''}
            </Text>
          </View>
          {shift.photo_url ? <Image source={{ uri: shift.photo_url }} accessibilityLabel={t.duty.checkInPhoto} style={styles.photo} /> : null}
        </View>
        {shift.flags.map((f) => (
          <Text key={f.code} style={[font.small, { color: colors.warn }]}>
            {f.text}
          </Text>
        ))}
        {shift.spells.map((s) => (
          <SpellRow key={s.from} spell={s} onReason={onReason && ((reason) => onReason(shift, s.from, reason))} />
        ))}
      </Card>
      {shift.updates.length ? (
        <Card style={styles.pad}>
          <Text style={font.label}>{t.duty.sentFrom}</Text>
          {shift.updates.map((u, i) => (
            <Text key={`${u.at}-${i}`} style={font.body}>
              {clock(u.at)} · {u.what} ·{' '}
              <Text style={{ color: u.state === 'away' ? colors.warn : colors.muted }}>
                {u.state === 'away' && u.distance_m !== null ? t.duty.away(far(u.distance_m)) : t.duty.state[u.state]}
              </Text>
            </Text>
          ))}
        </Card>
      ) : null}
    </View>
  )
}

function SpellRow({ spell, onReason }: { spell: Spell; onReason?: (reason: string) => Promise<unknown> }) {
  const { t } = useWords()
  const clock = useClock()
  const long = useDuration()
  const [asking, setAsking] = React.useState(false)
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState('')
  const where =
    spell.state === 'away' && spell.distance_m !== null
      ? t.duty.away(far(spell.distance_m))
      : spell.state === 'site' && spell.at_site_name
        ? t.duty.atOther(spell.at_site_name)
        : t.duty.state[spell.state]
  const save = async () => {
    if (!onReason) return
    setBusy(true)
    setError('')
    try {
      await onReason(reason.trim())
      setAsking(false)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <View style={styles.spell}>
      <StateMark state={MARK[spell.state]} />
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={font.strong}>
          {where} · {long(spell.minutes)}
        </Text>
        <Text style={styles.mono}>
          {clock(spell.from)} – {clock(spell.to)}
        </Text>
        {spell.reason ? <Text style={font.body}>“{spell.reason}”</Text> : null}
        {asking ? (
          <View style={{ gap: space.sm, marginTop: 4 }}>
            <TextInput
              value={reason}
              onChangeText={setReason}
              placeholder={t.duty.whyHint}
              placeholderTextColor={colors.faint}
              accessibilityLabel={t.duty.sayWhy}
              maxLength={200}
              autoFocus
              style={styles.input}
            />
            {error ? <Text style={[font.small, { color: colors.danger }]}>{error}</Text> : null}
            <Button small label={t.duty.save} busy={busy} disabled={reason.trim().length < 2} onPress={() => void save()} />
          </View>
        ) : null}
      </View>
      {onReason && spell.state !== 'site' && !asking ? <Button small kind="secondary" label={t.duty.sayWhy} onPress={() => (setReason(spell.reason ?? ''), setAsking(true))} /> : null}
    </View>
  )
}

const styles = StyleSheet.create({
  pad: { padding: space.md, gap: space.sm },
  top: { flexDirection: 'row', gap: space.md },
  figure: { ...font.bigFigure },
  mono: { fontFamily: family.medium, fontSize: 14, color: colors.muted },
  photo: { width: 84, height: 112, borderRadius: radius.md, backgroundColor: colors.sand },
  spell: { flexDirection: 'row', gap: space.md, paddingTop: space.sm, borderTopWidth: 1, borderTopColor: colors.lineSoft },
  input: { minHeight: 48, borderWidth: 1, borderColor: colors.field, borderRadius: radius.md, paddingHorizontal: space.md, fontFamily: family.body, fontSize: 16, color: colors.ink, backgroundColor: colors.card },
})
