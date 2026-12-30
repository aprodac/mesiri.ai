import type { Href } from 'expo-router'
import type { Section } from './day'

/** The rows of the day with a form of their own (MOB-05, 16, 18); the rest are told by voice or on their own page. */
export const FORMS: Partial<Record<Section, Href>> = {
  labour: '/attendance',
  work: { pathname: '/form/[kind]', params: { kind: 'work' } },
  received: { pathname: '/form/[kind]', params: { kind: 'received' } },
  used: { pathname: '/form/[kind]', params: { kind: 'used' } },
  issues: { pathname: '/form/[kind]', params: { kind: 'problem' } },
}

/** Where a row is told: its form, or its page. */
export const formOf = (section: Section): Href => FORMS[section] ?? { pathname: '/day/[section]', params: { section } }
