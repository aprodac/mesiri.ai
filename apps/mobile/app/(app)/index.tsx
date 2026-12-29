import * as React from 'react'
import { isOffice } from '../../src/lib/approvals'
import { useSession } from '../../src/lib/session'
import { OfficeToday } from '../../src/components/OfficeToday'
import { SiteToday } from '../../src/components/SiteToday'

/** Today: the site's day for a site role, everything at once for the office (MOB-25). */
export default function Today() {
  const { me } = useSession()
  return isOffice(me?.role) ? <OfficeToday /> : <SiteToday />
}
