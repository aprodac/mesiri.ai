import * as React from 'react'
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native'
import { useRouter, type Href } from 'expo-router'
import { Building2, ChevronRight, ClipboardCheck, Hammer, Handshake, Languages, LayoutGrid, LogOut, MapPin, HardHat, Stamp, CalendarDays, FilePlus2, FileText, Forklift, Layers, ReceiptIndianRupee, Ruler, Sun, Wallet, type LucideIcon, Scale, Store } from 'lucide-react-native'
import { LANGS, useWords } from '../../src/lib/i18n'
import { isOffice } from '../../src/lib/approvals'
import { personName, useSession, useSite } from '../../src/lib/session'
import { movesMoney, seesMoney } from '../../src/lib/money'
import { seesTeam } from '../../src/lib/duty'
import { useDuty } from '../../src/lib/useDuty'
import { Button, Card, CategoryTile, Chip, Label, PageHero, Screen, SectionHead } from '../../src/components/ui'
import { look, LOOKS, setLook } from '../../src/lib/look'
import { colors, family, font, radius, space } from '../../src/theme'

// More: the same hero as every tab, then plain grouped cards (site, language, the person). Site and language are
// settings, not kinds of site work, so they carry a neutral blueprint icon, not a category tile.

function SettingIcon({ children }: { children: React.ReactNode }) {
  return <View style={styles.settingIcon}>{children}</View>
}

export default function More() {
  const { t, lang, setLang } = useWords()
  const { me, signOut } = useSession()
  const { current } = useSite()
  const router = useRouter()
  const duty = useDuty()
  const office = isOffice(me?.role)
  const team = seesTeam(me?.role)
  const links: { label: string; to: Href; Icon: LucideIcon }[] = [
    office ? { label: t.work.title, to: '/work', Icon: Hammer } : { label: t.approvals, to: '/approvals', Icon: Stamp },
    { label: t.requests, to: '/requests', Icon: LayoutGrid },
    ...(movesMoney(me?.role) ? [{ label: t.money.title, to: '/money' as Href, Icon: Wallet }] : []),
    ...(seesMoney(me?.role) ? [{ label: t.bills.title, to: '/bill' as Href, Icon: FileText }, { label: t.extra.title, to: '/extra' as Href, Icon: FilePlus2 }] : []),
    { label: t.register.title, to: '/workers', Icon: HardHat },
    { label: t.subs.title, to: '/work-orders', Icon: Handshake },
    { label: t.suppliers.title, to: '/suppliers', Icon: Store },
    ...(office ? [{ label: t.quotes.title, to: '/quotes' as Href, Icon: Scale }] : []),
    { label: t.machines.title, to: '/machines', Icon: Forklift },
    { label: t.tools.title, to: '/tools', Icon: Layers },
    { label: t.expense.title, to: '/expense', Icon: ReceiptIndianRupee },
    { label: t.quality.title, to: '/quality', Icon: ClipboardCheck },
    { label: t.past.title, to: '/history', Icon: CalendarDays },
    { label: t.drawings.title, to: '/drawings', Icon: Ruler },
    ...(team ? [{ label: t.duty.team, to: '/team' as Href, Icon: MapPin }] : duty.info?.enabled ? [{ label: t.duty.title, to: '/duty' as Href, Icon: MapPin }] : []),
  ]

  return (
    <Screen>
      <ScrollView contentContainerStyle={styles.body}>
        <PageHero title={t.more} />

        <View style={styles.section}>
          <SectionHead label={t.switchSite} />
          <Card>
            <Pressable accessibilityRole="button" onPress={() => router.push('/switch-site')} style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.sand }]}>
              <SettingIcon>
                <Building2 size={18} color={colors.blueprint} strokeWidth={1.9} />
              </SettingIcon>
              <View style={{ flex: 1, gap: 2 }}>
                <Label>{current?.project.name ?? '—'}</Label>
                <Text style={styles.big}>{current?.site.name ?? '—'}</Text>
              </View>
              <ChevronRight size={20} color={colors.ink} />
            </Pressable>
          </Card>
        </View>

        <Card>
          {links.map((l, i) => (
            <Pressable key={l.label} accessibilityRole="button" onPress={() => router.push(l.to)} style={({ pressed }) => [styles.row, i > 0 && styles.next, pressed && { backgroundColor: colors.sand }]}>
              <SettingIcon>
                <l.Icon size={18} color={colors.blueprint} strokeWidth={1.9} />
              </SettingIcon>
              <Text style={[styles.big, { flex: 1 }]}>{l.label}</Text>
              <ChevronRight size={20} color={colors.ink} />
            </Pressable>
          ))}
        </Card>

        <View style={styles.section}>
          <SectionHead label={t.language} />
          <Card style={{ padding: space.md, gap: space.md }}>
            <View style={styles.rowPlain}>
              <SettingIcon>
                <Languages size={18} color={colors.blueprint} strokeWidth={1.9} />
              </SettingIcon>
              <View style={styles.chips}>
                {LANGS.map((l) => (
                  <Chip key={l.id} label={l.name} selected={lang === l.id} onPress={() => setLang(l.id)} />
                ))}
              </View>
            </View>
            <Text style={font.small}>{t.languageNote}</Text>
          </Card>
        </View>

        <View style={styles.section}>
          <SectionHead label={t.look.title} />
          <Card style={{ padding: space.md, gap: space.md }}>
            <View style={styles.rowPlain}>
              <SettingIcon>
                <Sun size={18} color={colors.blueprint} strokeWidth={1.9} />
              </SettingIcon>
              <View style={styles.chips}>
                {LOOKS.map((l) => (
                  <Chip key={l} label={t.look[l]} selected={look === l} onPress={() => void setLook(l)} />
                ))}
              </View>
            </View>
            <Text style={font.small}>{t.look.note}</Text>
          </Card>
        </View>

        <View style={styles.section}>
          <SectionHead label={t.signedInAs} />
          <Card style={{ padding: space.md, gap: space.md }}>
            <View style={styles.rowPlain}>
              <CategoryTile cat="people" size={40} />
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={styles.big}>{personName(me)}</Text>
                <Label>{me?.org_name ?? me?.organization_name ?? ''}</Label>
              </View>
            </View>
            <Button kind="secondary" label={t.signOut} icon={<LogOut size={18} color={colors.ink} />} onPress={() => void signOut()} />
          </Card>
        </View>
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: 12, paddingBottom: 24, gap: space.xl },
  section: { gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 64, paddingHorizontal: space.md },
  next: { borderTopWidth: 1, borderTopColor: colors.lineSoft },
  rowPlain: { flexDirection: 'row', alignItems: 'center', gap: space.md },
  settingIcon: { width: 40, height: 40, borderRadius: 13, backgroundColor: colors.blueprintPale, alignItems: 'center', justifyContent: 'center' },
  big: { fontFamily: family.display, fontSize: 20, lineHeight: 24, letterSpacing: 0.2, color: colors.ink },
  chips: { flex: 1, flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
})
