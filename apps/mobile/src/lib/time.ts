import * as React from 'react'
import { useWords } from './i18n'

/** A moment as a clock time in the person's language: "8:52 am". */
export function useClock(): (iso: string) => string {
  const { lang } = useWords()
  return React.useCallback((iso) => new Date(iso).toLocaleTimeString(lang === 'ml' ? 'ml-IN' : 'en-IN', { hour: 'numeric', minute: '2-digit' }), [lang])
}
