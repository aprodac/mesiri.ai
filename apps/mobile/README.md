# Mesiri mobile app (site engineer)

The site engineer's day on a phone: **Today** (the site's day as rows), **Work** (the week's plan, tasks, problems), **Stock**, **More**,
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

## Attendance and quick add (MOB-16, 29 Dec 2026)

- **Quick add**: hold the mic, or Add on Today. Machines have no form yet: they go through Speak.
- **Camera** (MOB-17): Photo on Quick add, the camera on Speak (hold it to choose from the phone), Photos and Today. The photo is shrunk to 1600 px, sent through the outbox to `POST /assistant/messages/photo`, and Mesiri shows what it read, to Save.
- **Photos by hand** (MOB-49): on the Work done form, or on today's work from the Photos page (`app/work-photos.tsx`). No AI reads
  them. The outbox saves the work, then sends each photo by itself (`photoUris`) to `/progress/activities/{id}/photos`.
- **Attendance** opens on what was told today, else on the last crew (up to 14 days back), and saves one report that
  restates the day and corrects the latest one. Overtime and work done are never copied from an earlier day; wages are
  kept but not shown. A trade another of today's reports also says can't go below 1 (the server would still count it).
- A save made with no signal is reopened from the phone and replaced, so the day is sent once.

## Work (MOB-18, 30 Dec 2026)

- `src/lib/work.ts`: the week's plan (`weekPlan`: started or starting by Sunday, not finished; an activity on no site
  shows at every site), my tasks, open problems. All the dashboard's own routes.
- Work done told from a plan line carries that line's own name and unit, so the server puts it on that BOQ line.
- Moving a task and closing a problem use `components/Decision.tsx`, as approvals do: never queued offline.

## Approvals (MOB-24, 29 Dec 2026)

- Office roles (`isOffice` in `src/lib/approvals.ts`) have an **Approvals** tab; site roles have **Work** there. The
  other one is under More, and so is Requests. What a person may see and decide is always the API's (`GET /approvals/waiting`).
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

## Today, Stock, Machines and Close the day (MOB-15, 19, 20, 21; 30 Dec 2026)

- **Deliveries** (`app/order/[id].tsx`): `POST /procurement/orders/{id}/receive`, opened on what is still to come. "More than ordered" comes back as a question with its own button.
- **Stock count** (`app/count.tsx`): the dashboard's own count; with `?id` it is the one opened from Approvals.
- **Machines** (`app/machines.tsx`): `POST /equipment/logs`; the day's figures replace each other.
- **Close the day** (`app/close.tsx`): reads `GET /dpr/projects/{id}/day`, sends with the same route the dashboard uses.
- **Sent twice, saved once** (MOB-12): every form save carries its `Idempotency-Key`. A 409 is retried only while the first send is still running; any other is shown.
- **Expense** (`app/expense.tsx`): `POST /expenses`, then the photo to its attachments (`photoTo` in the outbox: the record's key gives the same record if the signal goes between the two).
- **Past days** (`app/history.tsx`) and **Drawings** (`app/drawings.tsx`): read only.

## Today for the office (MOB-25)

`app/(app)/index.tsx` shows `SiteToday` to a site role and `OfficeToday` to an owner, admin, project manager or accounts. Its figures (`src/lib/office.ts`) are the reads of the dashboard's `role-home.tsx`; keep the two in step.

## The rest of Approvals, and Money (MOB-29, MOB-30)

A client bill and a week's labour on the BOQ are decided on the phone too. Labour is saved group by group exactly as the
page shows it (`placeOf` in `src/lib/approvals.ts`); a trade with no matching work is left for the dashboard.

`app/money.tsx` (More, for owner, admin and accounts) lists what clients owe and what suppliers are owed.
`app/receipt.tsx` records a client's money on one bill, live and never queued. A second try sends the same
`Idempotency-Key`, so a lost answer never records it twice. A supplier in the list opens the same page to record what was paid (MOB-31).

`app/give-task.tsx` (MOB-32: a task or a snag, with a photo) and `app/move.tsx` (MOB-33: material to another site) go through the
outbox like the other site forms.

`app/problem/[id].tsx` also corrects an open problem's words, kind or how bad it is (WEB-98).

`app/quality/` (MOB-36) is quality checks and cube tests. An answer goes through the outbox with `inOrder`, so a point
answered twice with no signal keeps its last answer; starting and passing a check are live.

`app/entry/[id].tsx` (MOB-35) opens one thing told today: work is corrected (what, how much, note) or taken back; a delivery
or a use is taken back and told again, by the office once it is in the books. Live, never queued.

`app/material/[id].tsx` (MOB-66), from a row in Stock, is every movement of one material at the site with what was left
after it; the office takes back a delivery or use of any day there.

`app/work-orders.tsx` and `app/work-order/[id].tsx` (MOB-67) are the work given to subcontractors: measuring goes through the
outbox, checking and taking off are live. The server leaves rates and money out for site roles.

`app/tools.tsx` (MOB-71) is what comes back to use again (plates, props, tools), per site. A loss is told in the used form
(`/form/used?lost=1`), sent as WASTAGE.

`app/plan.tsx` (MOB-70) is the project's whole schedule, opened from Work. `components/PlanDays.tsx`, on a work's page,
changes its days: the server's preview first, then the save. Live; only for who the server lets plan.

`app/bill/` (MOB-69) is the project's bills to the client (the dashboard's RA bills): make, put right, mark sent, what the
client passed. Live; the server allows one draft a project. `components/BillFacts.tsx` shows a bill here and in Approvals.

`app/extra/` (MOB-68) is extra work the client asked for (the dashboard's Variations), for who sees client bills. Live; a yes
puts it in the BOQ. `components/PickLine.tsx` picks a BOQ work, here and for labour in Approvals.

`app/place-order.tsx` (MOB-34) makes a purchase order from a site's request, live. If something is already ordered or asked
for, the server says so and the person decides.

## Looks (MOB-22)

Normal, Sunlight and Dark are three sets of the same colours in `src/theme.ts`. Use `solid`, `hero` or `alarm` for a fill under white words and `onBrand` for words on yellow; `ink` and `blueprint` are for words and lines and turn light in Dark.

## Android build (MOB-11, not run yet)

Needs an Expo account (and the Play Store account only for the second):

```bash
npx eas-cli build --profile preview --platform android      # an APK to install on a phone
npx eas-cli build --profile production --platform android   # the store's bundle
```

## iPhone build and TestFlight

Runs on Expo's servers, so no Mac is needed. Expo project `@ilan20/mesiri-mobile`; bundle ID `ai.mesiri.site`; App Store
Connect app `6855095724`. The signing certificate and profile are kept by Expo.

```bash
npx eas-cli@latest build --profile production --platform ios     # the signed build
npx eas-cli@latest submit --profile production --platform ios --latest   # send it to TestFlight
npx eas-cli@latest build --profile simulator --platform ios      # only to check that it compiles; no Apple login
```

The Apple API key (`.p8`) never goes in the repo. To submit, add `ascApiKeyPath`, `ascApiKeyId` and
`ascApiKeyIssuerId` under `submit.production.ios` in `eas.json` on your own computer, and do not commit them. `.easignore` at the repo root names what is sent to Expo: only this app
and the workspace files it installs from. A new shared package the app needs must be added there.
