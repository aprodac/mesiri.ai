# On-duty mode for site engineers (MOB-26)

Asked by Ilan in session, 29 Dec 2026: "we need a system for attendance like geofence or location tracking", because
"some site engineers will lie so the owners want to micro manage that", then "Build on-duty mode".

## Objective and value

Owners pay site engineers to be at the site and cannot tell when they are not. This says, for each engineer and day,
when they checked in, how long they were at the site, when they were away and how far, and where updates came from.

## Rules (what makes it fair, and legal)

1. **Never hidden.** The app says what is noted before the first check-in and asks for agreement (`duty_consents`, by
   version of the wording). A notice stays on the phone while on duty.
2. **Only between check-in and check-out**, at most 12 hours. Outside it, only *that* an update was sent.
3. **No positions are kept.** The phone sends one, the API turns it into a distance and drops it. No map of a person.
4. **A gap is a question, not proof.** "No location" is never shown as present or as away. The engineer can say why.
5. **Never blocks.** Outside the circle, without photo or location, the check-in is saved and flagged.
6. **Never touches pay.** Nothing here feeds wages, payroll or crew attendance.
7. **Off by default**, turned on by a company admin (`on_duty` in the company settings, own route only).

## How it works

- **Site location**: a point and a circle (50 to 2,000 m, 200 by default), set by standing there in the app or by
  pasting coordinates on the dashboard. A phone's own uncertainty counts for the engineer. Another of their own sites
  counts as work.
- **Check-in**: site, position, a photo from the camera (the app does not offer the gallery). Goes through the outbox
  (MOB-07), so it works with no signal; accepted up to 3 days late and shown as late.
- **While on duty**: a look about every 5 minutes. More than 20 minutes without one is "no location"; one stray point
  between two good ones is ignored. Android: a foreground service with its notice, needing only "while using the app".
- **Updates** sent from the app are stamped with where from. WhatsApp ones carry no location and are not listed.
- **Office**: Labour > Site engineers on the dashboard, More > Site engineers in the app: people with something to look
  at first. Admins and owners see all; a project manager their own projects; accounts nobody.
- **Evening**: one WhatsApp message to admins after 19:00, only when someone needs a look.

## Where it is

| Part | Place |
|---|---|
| Rules (distance, stretches, flags) | `backend/src/mesiri/domains/presence/logic.py` |
| Routes `/duty/*`, storage, evening message | `router.py`, `store.py`, `reminders.py` beside it |
| Tables | migration `0573_on_duty.py`: `site_pins`, `duty_shifts`, `duty_marks`, `duty_consents` |
| Phone | `apps/mobile/src/lib/tracker.ts` (what is noted), `useDuty.tsx`, `app/duty.tsx`, `app/team/` |
| Dashboard | `apps/dashboard/src/pages/OnDutyPage.tsx` |

## Limits and risks

- **Not proven on a real phone.** Some Android brands stop background apps to save battery; that shows as "no
  location". Needs testing on the phones engineers use (MOB-11).
- iPhone background looks are configured, not tested.
- A determined person can fake GPS on a phone that hides it, or hand the phone over after the photo.
- Photos and marks are kept without a limit: **how long to keep them is an open decision for Ilan.**
- Flags come from the server in English; the Malayalam notice needs a native speaker, as people agree to it.

## Rollback

Turn it off in Site engineers > Setup: check-ins and marks stop being accepted at once. Or revert the commit; the four tables can stay
(the downgrade of 0573 refuses while there are check-ins).
