import { ScrollView, StyleSheet } from 'react-native'
import { useLocalSearchParams } from 'expo-router'
import { useQuery } from '@tanstack/react-query'
import { ApiError } from '../../src/lib/api'
import { fetchDutyPerson } from '../../src/lib/duty'
import { useWords } from '../../src/lib/i18n'
import { DutyDay } from '../../src/components/DutyDay'
import { BackHeader, Loading, Notice, Screen } from '../../src/components/ui'
import { space } from '../../src/theme'

// MOB-26: one site engineer's day, as they see it themselves, with the check-in photo.

export default function Person() {
  const { t, lang } = useWords()
  const { user, date } = useLocalSearchParams<{ user: string; date: string }>()
  const q = useQuery({ queryKey: ['duty-person', user, date], queryFn: () => fetchDutyPerson(user, date), refetchInterval: 60_000 })
  const day = new Date(`${date}T12:00:00`).toLocaleDateString(lang === 'ml' ? 'ml-IN' : 'en-IN', { weekday: 'short', day: 'numeric', month: 'short' })
  return (
    <Screen>
      <BackHeader title={q.data?.name ?? t.duty.team} subtitle={day} />
      <ScrollView contentContainerStyle={styles.body}>
        {q.isLoading ? <Loading label={t.loading} /> : null}
        {q.isError ? <Notice text={q.error instanceof ApiError ? q.error.message : t.couldNotLoad} /> : null}
        {q.data && !q.data.shifts.length ? <Notice tone="info" text={t.duty.notIn} /> : null}
        {q.data ? <DutyDay day={q.data} /> : null}
      </ScrollView>
    </Screen>
  )
}

const styles = StyleSheet.create({ body: { paddingHorizontal: 12, paddingBottom: 32, gap: space.lg } })
