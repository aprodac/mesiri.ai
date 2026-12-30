import * as React from 'react'
import { useSite } from '../src/lib/session'
import { SiteToday } from '../src/components/SiteToday'
import { BackHeader } from '../src/components/ui'

/** MOB-25: one site's day, opened from the office's Today. */
export default function SiteTodayPage() {
  const { current } = useSite()
  return <SiteToday top={<BackHeader title={current?.site.name ?? ''} subtitle={current?.project.name} />} />
}
