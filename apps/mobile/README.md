# Mesiri mobile app (site engineer)

The site engineer's day on a phone: **Today** (the site's day as rows), **Site** (stock), **Requests**, **More**,
and the mic in the middle of the bottom bar that speaks to the same Mesiri as WhatsApp.
Design and build order: [docs/plans/mobile-site-engineer-plan.md](../../docs/plans/mobile-site-engineer-plan.md)
(tracker section MOB).

Expo 54 + expo-router. Every call is the dashboard's own API, as the signed-in person.

## Run it

```bash
pnpm install --filter @mesiri/mobile...
cd apps/mobile
EXPO_PUBLIC_API_URL=http://<your-computer's-ip>:8000 npx expo start   # Expo Go on an Android phone
```

Without `EXPO_PUBLIC_API_URL` the app talks to production (`https://api.whatsapp.mesiri.ai`).
After changing it, start with `--clear`: Metro caches the old value.

To look at the screens in a browser (Chromium at 390 px): `npx expo export --clear --platform web`, then serve
`dist/`. The browser build is for looking only: Chrome records WebM, which the voice route refuses; phones
record m4a, which it takes.

## The look: the blueprint system (MOB-14, 22 Nov 2026)

Design: canvas page V4 and [mobile-ux-v2-plan.md](../../docs/plans/mobile-ux-v2-plan.md) §4c–4d. Tokens in
`src/theme.ts`, parts in `src/components/ui.tsx`; new screens use those, never their own colours or sizes.

- **Colours, one job each:** paper `#f8f7f3` (ground), white cards, drawing ink `#15233f` (words, structure, the
  bottom bar, navy actions), blueprint `#1e3a6e` (the one hero per screen; its drawing grid only on Today's title
  block), highlighter yellow `#ffd23f` (do this now), brick `#c4472f` (something is wrong).
- **Four cues, the same everywhere:**
  - `CategoryTile`: what kind of thing (people, work, materials, machines, problems, photos, weather), one tinted tile
    and icon each (`category` in the theme).
  - `StateMark`: what state, by shape and colour: done ✓, to tell (dashed), needs attention !, waiting, not saved yet
    (dashed yellow), from your voice.
  - `TimeChip`: how urgent: solid = act now (OVERDUE, TODAY, ANSWERED), outlined = know it (TOMORROW, OPEN).
  - Actions: **one `accent` (yellow) button per screen**, `primary` navy on a card, `secondary` outline, `text` to look;
    `MesiriPanel` whenever Mesiri talks.
- **Soft shapes:** cards 18–22 px, pill buttons and chips. The bottom bar is a floating ink pill with the yellow mic.
- **Type:** Archivo Narrow headings (swap in `family`), Archivo text, JetBrains Mono for figures and references.
  Malayalam falls back to the phone's Noto Sans.

## Work done, photos and problems (MOB-17, part of MOB-18, 29 Dec 2026)

- **Work done** (`app/work.tsx`): which work (the names this site already uses are one tap), photos, how much, where (the project's floors and rooms), finished or still going on. It posts to `/progress/activities`, as the dashboard does; no AI reads it.
- **Photos** always belong to a piece of work. Each is made small on the phone (under 700 KB) and sent on its own to `POST /progress/activities/{id}/photos` (the route the dashboard uses, WEB-106) after the work is saved. With no signal the work and its photos wait in the outbox; when the work is saved its photos take its place there in one step, so none is lost; the server names a photo by its contents, so none is added twice.
- **Problems** lists everything still open at the site, from any day, with Solved. Solved needs signal.
- The parts every form shares (field, field mic, inputs) are in `src/components/fields.tsx`.

## Attendance and quick add (MOB-16, 29 Dec 2026)

- **Quick add**: hold the mic, or Add on Today. Machines have no form yet: they go through Speak.
- **Attendance** opens on what was told today, else on the last crew (up to 14 days back), and saves one report that
  restates the day and corrects the latest one. Overtime and work done are never copied from an earlier day; wages are
  kept but not shown. A trade another of today's reports also says can't go below 1 (the server would still count it).
- A save made with no signal is reopened from the phone and replaced, so the day is sent once.

## Approvals (MOB-24, 29 Dec 2026)

- Office roles (`isOffice` in `src/lib/approvals.ts`) have an **Approvals** tab; site roles have **Requests** there. The
  other one is under More. What a person may see and decide is always the API's (`GET /approvals/waiting`).
- `app/approval/[kind].tsx` is one page for every kind: the facts read fresh, then the decision, through the module's own
  route. No button until the facts have loaded. Decisions are never put in the outbox: they move money and stock.
- Client bills, labour on the BOQ and stock counts are listed, and decided on the dashboard.

## Where things are

| | |
|---|---|
| `app/` | Screens (expo-router): `(app)/` the four tabs, `speak.tsx`, `switch-site.tsx`, `quick-add.tsx`, `day/[section].tsx`, `form/[kind].tsx`, `attendance.tsx`, `approval/[kind].tsx`, `duty.tsx` (check in), `team/` (the office's view of site engineers), `login.tsx` |
| `src/lib/mesiri.ts` | The API routes the app uses, with their shapes |
| `src/lib/session.tsx` | Who is signed in; the working site |
| `src/lib/day.ts` | The site's day as Today's rows |
| `src/lib/attendance.ts` | The attendance form's rules: which reports count, the last crew, what a save sends (`pnpm check`) |
| `src/lib/tracker.ts` | On duty (MOB-26): what the phone notes between check-in and check-out, and what waits for signal. `EXPO_PUBLIC_DUTY_EVERY_MS` shortens the 5 minutes for a test build |
| `src/lib/i18n.tsx` | The app's words, English and Malayalam |
| `src/lib/recorder.ts` | Voice note settings (AAC in .m4a, mono, 16 kHz, up to 60 s) |
| `src/theme.ts` | Brand colours and sizes (48 px touch targets, 56 px main actions, 72 px mic) |

`react`, `react-dom` and `react-native` are pinned to what Expo 54 expects (19.1.0 / 0.81.5); the dashboard
uses a newer React, and a mismatch renders nothing.
