# The WhatsApp assistant, v3: one model, one SOP, the dashboard's own API

> The one document for v3 (the "API agent"). Asked by Ilan, 1 Nov 2026: *"one base prompted
> model, and just that. The rest is the same backend API calls the web dashboard uses, opened to
> the AI so it understands which to use when."* Tracker WA-119 … WA-132 (and [203], [204]).
> Code: `apps/whatsapp-assistant/src/agent_api/`. v2 (removed): [assistant-v2.md](assistant-v2.md).
>
> **Locked 2 Nov 2026: v3 is the assistant's architecture** (Alan and Ilan approved). v2 is removed
> (WA-134); classic serves real customers until they are moved (WA-137), then it is deleted (WA-138).

## What Mesiri is: a site engineer who lives inside the software

> Agreed in session, 5 Nov 2026 (after [248] and PRC-02). Every v3 change is built toward this picture.

Mesiri is an experienced site engineer that every worker can talk to on WhatsApp, and that can record
what they say into the company's system. Not a form, not a chatbot with menus.

| The engineer's… | In v3 | A problem here is fixed by… |
|---|---|---|
| **Head**: understands and knows the trade | the model + `SOP.md`: their languages (Malayalam, Manglish, Hindi, voice), construction knowledge (rates, mixes, quantities, methods), answering like a senior engineer on the phone | a rule in `SOP.md`, or a better model (control panel `api_agent` route) |
| **Hands**: does the work in the system | the tools = the dashboard's own API routes (`tools.py` `ALLOWED`) | adding a route to `ALLOWED` (the dashboard gets it too) |
| **Office rules**: what is recorded must be right | the code around the model: the right material and site, no made-up quantity or worked-out number, nothing claimed saved that was not, one Save | a check in `agent.py` / `materials.py` (or the API itself when it is a business rule) |

What follows from it:

- **The worker only talks.** One message, one Save tap. The engineer works out the rest: the site, the
  date, the unit, the category, the English word. Translating, matching and placing are the engineer's
  job, never the worker's ([248]: never "say cement in English").
- **The AI thinks, the code decides what is recorded.** The model may read a message wrongly; the code
  never lets that become wrong data. That split is why it can be trusted with a company's records.
- **A question is answered, not recorded.** A trade question gets an engineer's answer from its own
  knowledge; a question about their records gets it from the tools. Structural and safety answers always
  end with "a structural engineer must check it on site".
- **"Mesiri can't" is rare.** A good engineer has an answer or a next step. A real gap goes to the team
  (`tell_the_team`) and comes back as a fix.
- **How good the engineer is** depends on the model it runs on and on real use: every change is proven on
  real WhatsApp conversations, not only scripted tests.

## In one picture

```
WhatsApp message (text, voice note, photo, button tap)
   -> journey: sender known? company active? trial cap? assistant_mode = "api"?
   -> v3
        facts up front (read through the API as the sender, in parallel):
            projects + sites, materials + aliases, units, what is recorded today,
            entries waiting for Save, the message's language, today + 2 days of conversation
        one model + SOP.md + 43 tools = the dashboard's API routes (+ web_link, ask, feedback)
            GET  -> runs at once (answers questions)
            POST / PATCH -> prepared, NOT saved: goes into the ready list
        reply = the TO SAVE card of the ready list (picture, drawn by code) + one short line
                + Save / Edit / Cancel (WA-210; lines with no card stay as text)
   -> person taps Save (or says "save it")
        -> the entries go to the API as that person (same checks as the dashboard)
        -> "✅ Saved." + links (previewed list) / "Saved" lines + the green SAVED card (no preview)
```

## The basics (WA-192)

Agreed with Ilan, 4 Nov 2026. Ten things that must always hold, whatever the person sends. A new
feature does not ship if it breaks one. Taken from the SOP, the code and the inbox complaints.

**How to hold them:** in code wherever code can decide; the SOP only backs it up. The ones that keep
breaking are the ones resting on the model following a written rule ([235], [236] and [238] all came
after [230] was marked done).

| # | Basic | Held by, 4 Nov 2026 | Open or recent |
|---|---|---|---|
| 1 | **Save in English, reply in their language.** Every saved field is English; the reply and card line stay in theirs | Code (`fill.py`: non-English body text is refused back to the model). Manglish in Latin letters rests on the SOP | [243] landed `5dd2fef2` |
| 2 | **Lose nothing.** Every part of a message is saved or asked about | SOP rules 1 and 4, some code ([229]); since 5 Nov a number said that nothing kept gets one more try (WA-198) | [237], [234], [232] |
| 3 | **Say "saved" only when it saved.** Prepared is not saved | Code (`reply_guard.py`, WA-193): the claim is cut from the model's words; "saved" with no tool gets one more try | |
| 4 | **Never change their data.** Same number, same unit, no swapped material | Materials in code; since 5 Nov a worked-out quantity goes back once (WA-200) | |
| 5 | **Never create a duplicate.** Recognise what already exists | Repeat saves in code (idempotency key, "Already saved at"); a listed material ([243]) and a listed vendor (WA-201) are matched; workers blocked on approval (WA-202) | [242] |
| 6 | **Right site, right person, right day** | Code (`decide_site`, missing date filled with today) | |
| 7 | **Work it out first.** At most one question, with buttons and a way out | SOP rules 2 and 3; code since 5 Nov: an unknown material is held as new (WA-194), an unknown size or a missing unit never blocks a line (WA-197) | [232] |
| 8 | **One reply language.** No mixing, in their script | Decided by code; the wording is the model's, with some code-side checks ([231]) | [239] |
| 9 | **Never show internal things.** Ids, error messages, memory notes | Code (`reply_guard.py`, WA-193): ids and API-error sentences are cut; links keep theirs | [242] for the root cause ([226] fixed) |
| 10 | **Never a dead end.** Always an answer or a next step; check the tools before "I can't" | SOP rule 10; outage handling in code; since 5 Nov a "can't" with no tool looked at gets the tools first, and is passed to the team by the code if it stays (WA-199) | [227], [235], [236], [238], [204] |

Already covered, so not on the list: **access**. The agent works through the dashboard's API as the
person, with their permissions. These basics cover v3 only: companies made before 4 Nov stay on
classic until they are moved (WA-137).

## Status

- **The locked direction** (2 Nov 2026). Every new assistant feature is built here; classic gets
  only fixes for live breakage; v2's code is gone.
- **Live on the two test companies** (Mesiri Test Builders, Paraclette): `assistant_mode = "api"`,
  set by migration 0497 (deployed 1 Nov). **Every company created since 4 Nov starts on v3**
  (WA-176: `create_company` stores `assistant_mode = "api"`, so every door, WhatsApp signup, web
  signup and the control panel, gives the same answer). Companies made before keep classic until moved.
- Model: the `api_agent` row in the control panel (Providers page, "WhatsApp API agent"); unset,
  it uses the `agent` row (gemini-2.5-flash today).
- Not yet measured on real traffic beyond a few days of tester messages and two side-by-side
  runs (below). The real proof is the testers' messages.

## Classic vs v2 vs v3

| | **Classic** | **v2** | **v3 (API agent)** |
|---|---|---|---|
| Who understands the message | Code: classifier, planner, word lists; the model fills slots | One agent reads the whole message | One agent reads the whole message |
| Instructions | Spread through code and prompts | Skill files per module (`agent_v2/skills/*/SKILL.md`, ~270 lines) | One page, `agent_api/SOP.md` (principles) |
| What it calls | Workflows | Tools on the assistant's own toolbox | **The dashboard's API routes** (43) |
| How it saves | Its own workflows -> draft card -> Save | Draft card (classic's save path) -> Save | API request held -> Save -> the API |
| Business rules live in | The assistant | The assistant (shared with classic) | **The backend only** (same as the dashboard) |
| Code around the model | A lot (composer, templates, word lists) | Reply guards, number guard, early stop | Almost none: ready list, buttons, language line, feedback command |
| A new feature | Workflow + prompt + card | Skill + tools + evals | Add the API route to `ALLOWED` (the dashboard gets it too) |
| What it starts with | Today's records, card | Sites, card, catalog, last turns | Sites, materials + aliases, units, today's records, waiting list, 3 days of conversation |
| Memory | Last turns (2 h) | Last 10 turns (v2) / the day (v2_adk) | **Today + the 2 days before** (ADK day store) |
| Taps to save | Save (+ questions per field) | Save (+ card questions) | **One Save**; a needed question comes with buttons |
| Bill photo | Is it a bill? -> confirm -> account -> vendor | As classic (photos stay classic) | Read by vision -> one expense, photo attached -> **one Save** |
| Attendance sheet photo | Rows read -> labour card | As classic | Rows read by vision -> **one attendance report**, every row a line, recorded as a photo -> **one Save** (WA-135) |
| Site photo | Photo first, then "which work?" | None | Read by vision -> on the work its words, its answer or the card names -> **one Save**; an album joins with no model turn (WA-317) |
| Status | Real customers (until moved) | **Removed** (WA-134) | **Locked direction** |
| Feedback "mesiri bad ux" | — | `tell_the_team` -> team bot | Same tool, and the explicit command is passed on by code too |
| Receipt card after Save | Yes | Yes | Yes (same builder) |
| When the model fails | Retry, queue | Falls back to classic | Retry + queue on an outage; any other error falls back to **classic** (v2 until WA-134) |

**Why v3 does better on mixed messages** (the WA-123 runs): nothing between the model and the
reply cuts the message up, its tools are general reads ("what was reported", "the site's day")
rather than one tool per scenario, and it starts from the facts. **Where it is weaker:** it is
slower (about 2-5 s against 1-2 s), and it depends more on the model following the SOP.

## What the model starts with (`whatsapp._facts`)

- The person's projects and sites with ids (from the resolved sender). One site: "use it; never
  ask which site".
- The company's materials with their default unit and **aliases** ("Steel … also called: kambi,
  TMT"), and the units with ids: read through the API, cached 5 minutes per company.
- **What is already recorded today**: the newest 40 timeline entries, shown oldest first (who,
  what, when, which site). "Did anyone report labour?" needs no lookup; a repeated delivery is
  pointed out before it is prepared. Never cached.
- The entries **waiting for Save** (numbered), so "save it", "cancel the second one" and
  corrections work.
- The **language and script** of the message, decided by the code (the shared detector,
  `runtime.agent.wording.language_of`): Manglish stays in Latin letters. **A language the person
  chose wins** (WA-169): `users.reply_language` (migration 0501; english / manglish / malayalam /
  hindi / hinglish, NULL = follow each message), read each turn with `GET /me/preferences` beside the
  facts (0.8 s cap; unreadable = the last one known). One decision, `whatsapp._turn_language`. Set with
  `PUT /me/reply-language` (tool `set_reply_language`, a normal Save; `auto` clears it).
- The **conversation of today and the two days before** (`memory.DayMemory`): the same Postgres day
  store (`day_store.py`; `assistant_sessions`, migration 0496), app name `mesiri_api`. Today in full
  (120 messages), the two days before their last 30, each marked with its day. Read in parallel
  before the model; written after the reply is sent (never on the wait). The ready list is kept
  as a short note, not its format (the model used to copy it). Without google-adk: Redis per day.

## The tools (`tools.py`, `ALLOWED`)

Each tool is one route the dashboard calls, built from the app's OpenAPI document (path, query and
body fields; `$ref` inlined; valid values shown as enums). A route missing from the API fails the
build and the test. Every write also takes `confirm_line`: the line the person confirms.

| Area | Reads (run at once) | Writes (held until Save) |
|---|---|---|
| Projects / sites | `list_projects`, `list_sites` | — |
| What happened | `day_summary`, `timeline` | — |
| Materials | `search_materials` (name or alias), `list_units`, `stock_levels`, `stock_check`, `list_receipts`, `list_usage` | `record_receipt`, `record_usage`, `record_transfer` |
| Labour | `labour_attendance`, `list_workers` | `record_attendance` |
| Work and issues | `work_progress`, `list_issues` | `record_work`, `report_issue`, `resolve_issue` |
| Money | `list_expenses`, `expense_categories`, `money_accounts` | `record_expense` (bill photo attached by code) |
| Site day, DPR | `site_day` | `set_site_conditions`, `send_dpr` (only when asked, this turn only) |

Plus three tools of v3 itself: `ask` (one question, 2-3 options as buttons),
`save_ready_entries` / `drop_ready_entries` (only offered when entries wait), and `tell_the_team`
(`feedback.py`; v2's tool until WA-134, one definition).
While a size question is open the model also has `size_not_known` (WA-268): it reads "I don't know" in any
words, and the code answers as it does for the 🤷 button.

Files and pictures the code sends itself (`actions`, run at once, nothing to Save): `send_document` (DOC-05),
`send_report` (the weekly or monthly report PDF, PRC-20; a week nobody named is the last 7 days ending today,
WA-302/303, `documents.rolling_week`, also applied to the `period_report` / `portfolio_report` reads), and
`send_stock_list` (WA-304, `stock_images.py`: stock of more than one material drawn as pictures from
`GET /materials/inventory`, as many as the list needs, minus stock marked CHECK). The model only says one line after.
A read of a week nobody named (`period_report`, `portfolio_report`) also sends the report PDF, by the code (WA-306):
the model chose the text read for "orachcha motham progress report" though the SOP says the PDF.

### Tools on demand (WA-277 step E, per company, off by default)

Approved by Ilan, 11 Nov 2026. Every call carried all 131 tool definitions (about 22,000 tokens, more than half the
call) when production had called 38 of them in ten days. With the company setting `tools_on_demand` = `on`:

- A call carries the **core** tools (40: everything the daily site talk uses; every tool production called up to
  11 Nov is core) and one small tool, `open_tools`, that lists the other **areas** in one line each: orders, quotes,
  stock_control, wages, machines, take_back, payments, plan_and_cost, subcontractors, setup, reports_out
  (`agent_api/tool_areas.py`, `AREAS`). A tool is core unless it is named in an area, so a new route on `ALLOWED`
  is offered at once.
- The model calls `open_tools(area)`; the run stops there and goes on at once with that area's tools in the list
  (one extra model call on that message). What it had already prepared is held and named, so nothing is prepared twice.
- The **SOP rules that are only about one area** (13, 15, 16, 18, 19, 20, 21, 22, 24, 25, 26; `AREA_RULES`) leave the
  prompt with their tools, one line in their place, and come back word for word when the area opens.
- An opened area stays open in that chat for 12 hours; an entry waiting for Save keeps its area open. (Until
  12 Nov the chat did not keep it: `areas` was missing from the state keys that are saved; fixed with WA-278.)
- Opening an area is not "looking something up": the reply checks do not count it; it is first in the turn's trace.
- "Can't" with an area still closed: the code's one more try says where the other tools are.
- Measured from the definitions (4 characters a token): tools 22,100 -> 7,800 tokens, SOP 10,400 -> 7,600; about
  17,000 tokens less on a call that opens nothing. **Not yet measured on the real model.**
- Switch: `PUT /admin/organizations/{org_id}/settings` `tools_on_demand` = `on` | `off` (read every 10 minutes).
  **On for Mesiri Test Builders since 11 Nov** (migration 0547, asked by Ilan); off for every other company.
  The saved conversations on the real model read `MESIRI_TOOLS_ON_DEMAND` (the `SOP eval` workflow's
  `tools_on_demand` input, default on).

## The state the code owns (WA-278, from 12 Nov 2026)

v3 was written with "almost no code around the model". What that left out is a place in code that owns the
conversation's state; it grew instead as separate guards (about 5,000 lines by 11 Nov), and the faults that kept
coming back were the gaps between them: a line thrown away while a question is open, a tap that does not know what
it answers, the model asked to do the same thing again. Agreed with Ilan, 12 Nov, after his live test on Aprodac:
no new engine; the missing layer is added in three parts, and a fix goes into one of them or it is a model-reading
case.

| Part | What the code owns | Status |
|---|---|---|
| 1. The draft across turns | A line once understood is never thrown away and never redone by the model. A question fills one gap in a held line. | **Site (WA-278), material choice, unit, person, and corrections of those (WA-280): one hold.** Sizes keep their own hold (the line already stays on the card with its size asked, WA-197). |
| 2. Every statement of fact | "Saved", "sent", "updated", "not saved" are the code's lines, from what happened. | In part (WA-193, WA-274, WA-277 F); the rest is WA-267. |
| 3. Memory as state | The model sees what is saved, what waits and the last few messages, not the day's chat replayed. | Built (WA-270 steps 3 and 4, 13 Nov): `agent_api/state_block.py`; with the company setting `memory_as_state` on, the model gets the block and today's last 6 messages instead of the replay. Off for every company until the live round (step 6). Plan: ASSISTANT_RELIABILITY_2026-11-10.md section 11. |

**Part 1, one hold (`agent.py` `hold_line`, `whatsapp.py`):**

- A write the code cannot finish without one answer from the person is **held**, with the call the model made
  (`ApiTurn.held` -> the chat's state `held`, 30 minutes; WA-278's older key `site_held` is still read). A hold is
  `{tool, arguments, gap, field, options, word}`; the gaps (WA-280):
  - `site`: the site is not known (WA-278);
  - `material`: their word is either of two listed materials ("metal": Aggregate 20mm or 40mm, [254]);
  - `unit`: no unit of the company's fits (a miswritten id whose card line names its unit is fixed, never asked);
  - `person`: two people could be meant ([207]).
  A correction (`change_ready_entry`) with the same gap is held the same way, with the key of the waiting line it
  changes (`entry_key`), so a number that moved never changes the wrong line.
- The model is told it is held and not to prepare it again or ask about it.
- The question is the code's line (`api.which_site`, `api.which_material`, `api.which_one`, `api.which_unit`,
  `api.which_person`; five languages) with the code's buttons; one question at a time (the first hold's).
- The answer, a tap (the option's words), the option typed short ("20mm") or said inside a longer message (a unit
  also as said: the code's unit check decides), is put in the held call's `field` by **the code**, which runs it:
  same tool, same figures; the card line names what was chosen. A bare answer runs no model at all; with more words
  the model runs, told what the code prepared, and a copy of a line the code just prepared is not added.
- A message that is not the answer ("ok", a word both buttons share, another request) drops nothing: the lines stay
  held and the question is asked again with that reply. A plain "cancel" lets them go.
- A report (`send_dpr`) is not prepared while updates wait, held or on the card: they are saved first.

## Saving

1. A write tool prepares an entry (`PendingWrite`: route, body, confirm line, idempotency key) and
   tells the model "ready, NOT saved". The SOP forbids "saved / recorded / njan record cheythu"
   until it is.
2. The reply is **one message: the draft slip** of the entries (`receipts.preview_card` ->
   `channel/receipt/draft_slip.py`, the "site ticket": DRAFT · NOT SAVED, one numbered row per line,
   not translated, within `PREVIEW_SECONDS` = 3 s) as the header image, the model's one short line,
   and **Save / ✏️ Edit / Cancel** (WA-208, WA-210, WA-215). Every line is on the slip, so the text
   lists none. No builder, or the card can't be drawn in time: the text
   list, as before. Edit asks the line's right figure and offers **🗑️ Remove** (that line only). A
   question asked with `ask` shows its options as buttons (Save last).
3. **Save** (or "save it" in words) sends each entry to the API as the person, with its
   idempotency key (a repeated tap records once). The API's own checks decide; a refused entry
   stays in the list with a plain reason in their language, the saved ones go.
4. After Save of a list shown on its card and all saved: **"✅ Saved."** and the record links, no
   second card (WA-210). Otherwise (no preview, or a line refused) the **"Saved" lines, then the
   green SAVED card** (`receipts.py`; within 4 s, never blocking the Save). Material in / used /
   transfer, expense, labour, work done and issues have a card.
5. Units: a unit the model names ("bags", "chaakku", "nos", "rod") is turned into the active
   unit id in code (`units.py`, the shared `runtime.unit_words` table), when prepared and when
   saved; an unknown unit gets unit buttons before Save.

Entries wait per person in Redis for a day. Every button names what it belongs to: Save / Edit / Cancel carry their card's id, and an older card's tap acts on that card's own lines still waiting (WA-263); a question's option buttons carry the question's id, and a tap on a question that is no longer the open one is answered by the code, changes nothing, and shows what is waiting now (WA-266).

## Fewest taps (SOP rule 1)

- Work it out instead of asking: the only site, the site used most recently, today's date,
  vendor / category / work item as their words (the API matches or creates them: no "new vendor"
  step).
- One question at most, with buttons. Never ask to confirm what the ready list already shows.
- A bill photo: no "is this a bill?"; the expense is prepared from what the photo shows and the
  photo is attached: one Save.

## Photos, voice notes, calls

- **Voice notes**: transcribed first (the existing pipeline), then handled as text.
- **Attendance sheets** (WA-135): the vision step transcribes every row (`workers`); `SOP.md` rule 2
  makes it ONE `record_attendance` with every row a line; a row it could not read ("?") becomes a
  headcount line of its trade, never a person named "?". Entries record how the message came:
  `whatsapp_image` for a photo or document, `whatsapp_voice` for a voice note (the tools' fixed
  `whatsapp_text` is replaced by the code: `whatsapp._channel` -> `agent.run(channel=...)`).
- **Photos / documents**: read by the existing vision step (`pipeline.describe_media`), then
  handled as words; the photo's key is attached by the code: a bill to its expense (`bill_photo.py`), a photo of
  the site to its work (`work_photo.py`, WA-317). Only a picture the vision step calls a site photo goes on work: a
  client sees work photos once the day's report is approved, so a bill or a sheet never does. Two pieces of work it
  could be: the code asks with their names. Work already saved: `add_work_photo` (`POST /progress/activities/{id}/photos`).
- **Calls** (WA-118, `call.py`): the same checks as a message; on a call v3 gets **read tools
  only** (4 rounds, 10 s), so a call never writes; anything to record goes to the chat as the
  usual Save list. Off until a number is listed in `WHATSAPP_CALL_ANSWERS_ALLOWED`. No real call
  tested yet.

## Feedback goes straight to the team bot

- "mesiri bad ux", "this is confusing", a wrong reply, something Mesiri cannot do yet: the model
  calls `tell_the_team` (`feedback.py`), then does the rest of the message.
- **Why a Cancel (WA-146):** "Cancelled" comes with *Wrong site · Wrong amount · Something else*; the tap goes to
  the team bot as feedback naming the cancelled entries and tools. Every Cancel is traced (`cancelled`), and the
  production watch flags cancels and take-backs / corrections (`undo_*`, `correct_work`) as quiet failures (WA-147).
- **Saved conversations on the real model (WA-148):** a complaint becomes a replay test
  (`scripts/replay_to_test.py`); its live half runs the real model on today's `SOP.md` with the same words, facts
  (kept in the trace, 6,000 characters) and API answers. The `SOP eval` workflow runs them and posts a failure in the team group (not a deploy gate).
  It runs by hand only (WA-272, 10 Nov: one full run used 1.4 million input tokens, about 39,000 a call, and the
  key's top-ups ran out): 5 conversations unless "all" is chosen, inside a budget counted at high prices
  (WA-265); a refused key is caught by a 1-token check and reported once a day.
- **"Is this how you want it?" (TM-33, on since 2 Nov, Alan approved; `MESIRI_PREVIEWS`):** for a UX or feature request the team bot
  sends a picture of the planned reply with *Confirm* / *Change it* through `runtime/previews.py` (only to the person
  who asked, v3 companies, 24-hour window, once); the taps are answered by code in every mode (`preview_feedback`).
- **Reference and verdict (TM-21):** a reply that passed something on ends with its reference (`#a83836`),
  the same one the team group sees; for an unclear request Mesiri asks one question with buttons first.
  The "it works now" note has **Works ✅ / Still wrong ❌**; "Still wrong" goes back to the team bot.
- **The explicit command** "mesiri bad ux / bad ui / fix this / fix it" (+ the reason after it) is
  passed on by the code too, when the model did not (approved by Ilan 2 Nov as the one word-list
  exception, a command like "undo"): kind bad_ux / wrong_reply, about = Mesiri's previous reply.
- The turn's trace (`agent_api_turn`, calls with `args`) is read by the team bot's production
  watch (`teammate/brain/src/prod_watch.js`), then TM-18 Autobuild: plan -> build -> push -> the
  person is told in their chat when it works.

## When something fails

- A **provider outage** (quota, auth, timeout): one quick retry, then the queued reply in their
  language and a worker retry (the shared outage handling, `runtime.ai_outage`).
- **Any other error** (a bug in v3 or a tool): `FallBackToClassic`: the message is answered by classic
  (traced `handled: classic_fallback`; v2 answered it until WA-134).
- The AI account's **spending budget used up** (WA-143): no quick retries; the sender is told plainly
  that Mesiri's AI is paused and the message is kept; the team is alerted at once with what to do;
  the worker retries after 20 and 40 minutes.
- A **greeting** is answered by the code (the greeting menu): never needs the model.
- A model error before anything was prepared: one more try; no words after a lookup: asked once
  for the answer.

## Safety

- **Nothing is saved without the person's Save** (or their clear "save it").
- **Same access as the dashboard**: every call carries a 5-minute token for the sender
  (`create_access_token`, the login's claims); the API reloads the user, checks role, project and
  site access and binds the company, as for a dashboard request. Calls run in-process
  (`httpx.ASGITransport`) in their own task, so the company binding never leaks.
- **Only allowed routes**; a tool name not on the list is refused without a call.
- **Idempotency keys per company** on the new endpoints (a key from one company never meets
  another's).
- **A bill photo** is accepted only if that company's own WhatsApp received it.

## Links, corrections and set-up (WA-141, WA-142)

- **`web_link`** (`links.py`): a link to a dashboard page (today, a site's or project's day, issues,
  labour, workers, materials, projects, a project, team, company, expenses, an expense, accounts,
  vendors, analytics, photos). The model names the page and ids; the **code** builds the address from
  a fixed table (`MESIRI_DASHBOARD_URL`, default `https://app.whatsapp.mesiri.ai`), refuses an unknown
  page, a bad id or date, and adds the link to the reply if the model left it out. The dashboard
  still asks for login and shows only what the role allows.
- **Corrections and set-up**, all held for Save and run as the person: correct a work entry, see /
  acknowledge / won't-fix an issue, take back a receipt, usage, transfer or expense, add or change a
  material (and its aliases), add an expense category, create or change a project, add or change a
  site (project and site edits: admins, as on the dashboard). A project name the company already
  has is refused ("Rana Mart already exists", [207]).
- **Add a person to a project** ([207], owner-approved): `add_project_member`. The code matches the
  name said against the company's active people (`GET /projects/{id}/member-candidates`; buttons
  when two could be meant; never a new person) and the role words (classic's `role_words`); the API
  lets an admin or that project's manager add, with a role they may give.
- **Not on the list on purpose:** users and roles (they grant access), removing members, Workforce /
  Attendance deletes, and company modules (platform admins only today: WA-144 is the decision).

## Card check (WA-264, shadow)

The code checks every line as it is prepared (numbers they said, real materials and units, believable sizes, real
record ids), but not its meaning. `agent_api/card_review.py` + `CARD_REVIEW.md`: a second, cheap AI call (JSON, no
thinking) reads the latest turns, the message and the card's structured lines (what the person sees) and says ok /
wrong / unsure, each problem with the card line and the person's own words; the code drops a problem whose line is
not on the card or whose words they never said. Company setting `card_review` (off / shadow, default shadow): shadow
runs after the reply has been sent (no time added, nothing changed), writes the verdict to `journey_traces` stage
`card_review`, cost tagged `card_review`. Read it with
`SELECT stage_payload FROM journey_traces WHERE stage = 'card_review' ORDER BY created_at DESC`.
Next, once shadow shows it is right: an "on" mode that asks its one question before the card goes out.

## API changes made for v3 (the dashboard benefits too)

| Change | Item |
|---|---|
| Valid values in the schema: issue type / severity, weather, site working, hours lost, movement reason | WA-121 |
| `POST /labour/attendance` and `POST /progress/activities` (same save handlers as WhatsApp) | WA-122 |
| `POST /expenses` takes the bill photo (`media_object_key`, own company only) | WA-124 |
| `GET /materials` lists `aliases`; `search` matches an alias | WA-127 |
| `GET /me/preferences`, `PUT /me/reply-language`: the caller's own reply language (`users.reply_language`) | WA-169 |

## Measured so far

Two side-by-side runs on the real model, 8 site messages, same company for all three
(`Compare agents` workflow; a run costs model calls: start it only when needed):

- **gemini-2.5-flash, 1 Nov** (before the WA-124 fixes): classic 7 good / 1 partly, v2 6 / 1 / 1
  missed, v3 5 good / 3 partly; average reply 1.2 s / 1.6 s / 3.5 s.
- **gemini-3.6-flash, 1 Nov 19:41** (after WA-124): v3 7 of 8 right, the only one that answered
  every part of the mixed message; one miss ("OK." to a stock question, fixed since);
  2-5 s per reply.
- **Production, 2 Nov**: a units bug (fixed, WA-125), a list printed twice and "mesiri bad ux" not
  passed on (fixed, WA-130).

## Switching and rollback

Per company: `PUT /admin/organizations/{org_id}/settings` (platform admin) with `assistant_mode`
= `classic` | `api`. The retired v2 values can no longer be set; stored ones read as `api` (`v2`,
`v2_materials`, `v2_adk`) or `classic` (`v2_shadow`). Instant; no data changes; records saved
through v3 are ordinary dashboard records. Migration 0497's downgrade puts the two test companies
back on `v2`. Code rollback: revert.

## Code map

| File | What it does |
|---|---|
| `agent_api/SOP.md` | The whole prompt |
| `agent_api/tools.py` | `ALLOWED` routes -> tools from OpenAPI |
| `agent_api/tool_areas.py` | Tools on demand: the areas, `open_tools`, the SOP rules that travel with an area |
| `agent_api/app.py` | The API inside the worker: the routers the live app mounts, on the worker's pool |
| `agent_api/client.py` | Calls the API as the sender (token, in-process, own task) |
| `agent_api/agent.py` | One model run: tools, waiting list, ask, feedback, retries |
| `agent_api/whatsapp.py` | WhatsApp side: facts, reply, buttons, Save, memory, card, failures, feedback command |
| `agent_api/memory.py` | Today + 2 days in the ADK day store |
| `agent_api/day_store.py` | The Postgres day store (ADK session service; moved from v2 by WA-134) |
| `agent_api/feedback.py` | `tell_the_team`: feedback to the team bot (moved from v2 by WA-134) |
| `agent_api/units.py` | Unit words -> unit ids |
| `agent_api/receipts.py` | Ready entries -> the TO SAVE preview card (WA-210); saved entries -> the SAVED card |
| `agent_api/call.py` | WhatsApp calls (read-only) |
| `runtime/message_journey.py` | Routes a company on `api` to v3 after the sender checks |
| `scripts/api_agent_chat.py` | Try v3 from a terminal (dashboard login + Gemini key) |

## Testing

- `tests/agent_api/` (scripted model, no cost): tools from the real OpenAPI, the WhatsApp flow,
  facts, memory, receipts, feedback, units, outages. `tests/integration/test_api_agent_119_postgres.py`:
  the real routers on Postgres.
- Real model: `Compare agents` workflow (manual). (The deploy's live gate was taken off 2 Nov: the Gemini key's monthly cap, WA-111.)
  Both use the same Gemini key: mind its monthly cap (WA-111).

## Not done / next

Tracked in [V1_TRACKER.md](../plans/V1_TRACKER.md):

- **WA-136 Speed** (2-5 s against classic's 1-2 s): v3 now records its steps (`v3_before`,
  `v3_facts_memory`, `v3_model_tools`, `v3_send`, `v3_saved_card`, `v3_memory_write`, ...) on the
  journey timer, so `vps-perf` shows where the seconds go; cut the largest next. Production, 2 Nov
  (72 h): v3 turn p50 2.8 s, model round p50 1.7 s; the 10 failed of 16 v3 turns were all the Gemini
  monthly spending cap (WA-143).
- **WA-137 Move real customers**, one company at a time, after a few days of the testers' messages
  and a `Compare agents` run (ops: Alan / Ilan choose the first company; rollback is the setting).
- **WA-138 Delete classic** once no company is on it (needs approval: it holds the Labour and
  Attendance save paths classic customers use today).
- **WA-139 Roles on real data**: a non-admin tester (site supervisor on one site) through v3 in
  production. Scripted tests already check the token carries their role and a refused write is
  said plainly.
- **WA-140 Model**: `gemini-3.6-flash` looked better in the one run; price to check before switching
  (the `api_agent` row in the control panel).

## History

| Item | What |
|---|---|
| WA-119 | Pilot: tools from OpenAPI, API as the sender, writes held (materials) |
| WA-121 | On WhatsApp (`api` mode), all modules the API can write, schema enums |
| WA-122 | Attendance and work-done endpoints; both test companies switched (0497) |
| WA-123 | `Compare agents` workflow |
| WA-124 | Facts up front, one-tap questions, bill photos, 3-day memory, wording, language |
| WA-125, WA-128 [203] | Units from `items`, unit words in code, list printed once |
| WA-126, WA-130 | Feedback to the team bot; the explicit command; memory without list format |
| WA-127 | Aliases and today's records up front |
| WA-129 [204] | Outages queued, other errors fall back to v2, greetings by code |
| WA-131 [203] | `send_dpr` only when asked, one turn |
| WA-132 | The SAVED card after a Save |
| WA-215 | The draft slip ("site ticket") replaces the receipt-style preview |
| WA-210 | The TO SAVE card before Save (one message with Save / Edit / Cancel), Remove one line, "typing..." kept after the ✅ |
| WA-118 | Calls (read-only) |
| WA-134 | **v3 locked** (Alan and Ilan, 2 Nov); v2 removed, failures fall back to classic |
| WA-135 | Attendance-sheet photos; entries record photo / voice / text |
| WA-169 | A chosen reply language is kept in the database and always wins |
| WA-192 | The ten basics written down |
| WA-193 | Basics 3 and 9 held by code (`reply_guard.py`) |
