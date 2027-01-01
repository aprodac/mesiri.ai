# Mesiri in ChatGPT, Claude and Gemini: one MCP connector (AIC-01, AIC-02, AIC-06)

> Asked 29 Nov 2026: "build a proper MCP or connector or plugin for ChatGPT, Gemini and Claude so that users can
> update through that". Plan approved in session the same day: **"approved, build it with read-only first"**.
> Writes asked the same day ("now write power also u give") and built as **AIC-02**.
> **Status: built, look up and record. On in production (`deploy.yml` step "AI connector switch"), and the "AI apps"
> module on for every company** (29 Nov: "turn ai apps module on by default for everyone"; migration 0569). Publishing in the apps' directories: below.

## In one line

One **remote MCP server** that Claude, ChatGPT and Gemini all connect to. Its tools are **v3's own**: the routes of
`agent_api/tools.py` `ALLOWED` (58 reads, 71 writes today; only `add_bill_photo` and `add_work_photo` are left out, they need a photo),
built by v3's own `build_tools` from the app's OpenAPI document.
Every call is made **as the signed-in person**, in process, so the dashboard API's role, project / site access and
company checks decide what they see. No new business logic, no workflow, no copy of the tool list.

```
ChatGPT / Claude / Gemini --POST /mcp (Bearer, aud=mesiri-mcp)--> ai_connector/mcp.py
     initialize | tools/list (ALLOWED; reads readOnlyHint, writes not) | tools/call
        -> grant checked (not revoked, person active in that company, module "ai_apps" on)
        -> agent_api.client.ApiClient(person's 5-minute token, via=ai_app, app=this app)   # no network hop
        -> the dashboard's own route (a write: through the entry path below, AIC-06) -> JSON back as the tool's text
```

## Where it lives

| Piece | File |
|---|---|
| Switches, PKCE, tokens, redirect hosts, discovery documents | `apps/whatsapp-assistant/src/ai_connector/oauth.py` |
| OAuth endpoints, consent API, Settings → AI apps API | `apps/whatsapp-assistant/src/ai_connector/router.py` |
| `/mcp` (Streamable HTTP, stateless JSON), reads and writes | `apps/whatsapp-assistant/src/ai_connector/mcp.py` |
| Clients, codes, grants (Postgres + in-memory twin for tests) | `apps/whatsapp-assistant/src/ai_connector/store.py` |
| Tables `oauth_clients`, `oauth_grants` (RLS by company), `oauth_codes` | `backend/migrations/versions/0567_ai_connector_oauth.py` (additive) |
| Module `ai_apps` (on for everyone since migration 0569; off per company in the control panel) | `backend/src/mesiri/domains/organizations/settings.py` `MODULES` |
| Mounted on the live app | `apps/whatsapp-assistant/src/runtime/lifecycle.py` |
| Consent page `/connect`, Settings → AI apps `/settings/ai-apps`, login `?next=` | `apps/dashboard/src/pages/ConnectPage.tsx`, `AiAppsPage.tsx`, `lib/ai-apps.ts`, `lib/api.ts` |
| Gemini CLI extension | `tools/gemini-extension/` |
| Activity log names AI-app changes | `backend/src/mesiri/http/activity.py` `_source`, migration 0568, `audit/activity_router.py`, `ActivityLogPage.tsx` |
| Switched on in production | `.github/workflows/deploy.yml` step "AI connector switch" |
| Tests | `apps/whatsapp-assistant/tests/unit/test_ai_connector_aic01.py` (51), `tests/integration/test_ai_connector_postgres.py` (2) |

It sits in the assistant app because that is the app production runs (`infra/mesiri.service`) and v3's tool builder
lives there: imported, not moved, so no shared component changed.

## Sign-in (OAuth 2.1)

1. `POST /mcp` with no token → **401** with `WWW-Authenticate: Bearer resource_metadata=".../.well-known/oauth-protected-resource"`.
2. The app reads `/.well-known/oauth-protected-resource` and `/.well-known/oauth-authorization-server` (also served
   as `/.well-known/openid-configuration`).
3. `POST /oauth/register` (dynamic client registration, public clients only). **Redirect hosts are limited** to
   `chatgpt.com`, `chat.openai.com`, `claude.ai`, `claude.com` (https) and `localhost` / `127.0.0.1` (a CLI's own
   callback); more with `MESIRI_AI_CONNECTOR_REDIRECT_HOSTS` (comma separated), e.g. Gemini Enterprise's host once known.
4. `GET /oauth/authorize` checks the client and its exact registered `redirect_uri` (never redirects anywhere else)
   and PKCE `S256`, then hands the request to the dashboard: `<dashboard>/connect?...`.
5. `/connect` (behind the normal login; the login now comes back with `?next=`): "**Claude wants to use Mesiri** …
   as Ravi at Acme Builders … Read only … you go back to claude.ai". Allow → `POST /oauth/consent` with the
   person's dashboard login → a grant and a one-time code (hash kept, 5 minutes) → back to the app.
6. `POST /oauth/token`: `authorization_code` (+ `code_verifier`) or `refresh_token`. A wrong verifier ends the grant.

**Tokens.** Access: JWT, 1 hour, `aud = mesiri-mcp`, naming the grant. Every dashboard route decodes without an
audience, and PyJWT refuses a token that has one, so **a connector token opens `/mcp` and nothing else** (tested).
Refresh: random, hash only, **replaced every use**. A sample-company token cannot approve, nor can a connector token.

**Stopping it.** On every call and refresh the grant must be un-revoked, the person `active` and still in the grant's
company, and the company's `ai_apps` module on. So any of these stops an app at its next call: Disconnect in Settings
→ AI apps (`DELETE /me/ai-apps/{id}`, only the person's own), `POST /oauth/revoke`, removing or deactivating the
person, or switching the module off.

## Writes (AIC-02)

- **Who can:** a grant with scope `read write` (every grant made from AIC-02 on). An older `read` grant lists only
  reads; a write asks the person to connect again. The person's own role decides the rest, in the API, as on the
  dashboard (a site engineer cannot pay wages there, nor here).
- **Confirm before save:** write tools are not marked read only, so Claude and ChatGPT show their own approve dialog
  before calling one (`destructiveHint` on every write that does more than add a record, AIC-04). The instructions and each write's description also
  tell the model to say what will be saved and wait for a yes. This replaces v3's Save card.
- **What is sent:** only the route's own body fields the tool lists. v3's hidden fields are never taken from the AI
  app; v3's fixed values (`source = whatsapp`) are left out, so the API's own default applies (the dashboard's).
  v3's extra arguments (`confirm_line`, `material_said`) are not in the schema.
- **Saved once:** each write carries a new `Idempotency-Key` (`ai-app-<uuid>`).
- **Logged:** the call's token is marked `via = ai_app`; the Activity log's recorder (`mesiri/http/activity.py`
  `_source`) writes `source = ai_app`, shown as "AI app" with its own filter (migration 0568 widens the check).
- **Not run for a host's model (said plainly):** v3's checks around a write in `agent_api/agent.py` (the material is
  the one they named, the number is one they said, a near vendor is the listed one, non-English text translated).
  They read the person's own WhatsApp words, which a host never sends. What holds instead: the API's own rules (the
  same as for a dashboard form), the host's approve dialog, and the instructions. Watch the first weeks' AI-app
  changes in the Activity log; a check that proves needed moves into the API so every way in gets it.

## Entries and their check (AIC-06)

> Ilan, 29 Dec 2026: "we need a panel for the other roles to accept or acknowledge", "Hold until accepted", "let it be
> choosable or configurable", "build everything that is not built". This section replaces the "saved at once",
> "Saved once" and "Not run for a host's model" points above.

```
write tool -> entries.submit: shape, scope, their words, near names -> one row in ai_app_entries
   sender may check this kind themselves ........ saved now ............ saved
   company setting ai_app_entries = count ....... saved now ............ unchecked -> accepted | sent_back
   company setting ai_app_entries = hold (default) nothing saved ........ pending   -> accepted (saved now) | sent_back | withdrawn
```

- **Who checks** (`domains/ai_entries/rules.py`): site records and orders: project managers and admins; expenses: those
  who may see expenses; payments and wages: finance and admins. Within the projects and sites they reach; one with no
  project needs someone who reaches every project. **Nobody checks their own.** No AI app can accept: its token opens
  only `/mcp`.
- **Accept** makes the stored call as the person who sent it, with their role today, so every API rule runs then.
  One reviewer can claim it; `Idempotency-Key: ai-entry-<id>`. If the API refuses, it stays waiting with the reason.
  A blank day is filled when it is sent, and a problem keeps the time it was reported, so a late Accept moves nothing.
- **Sent back in `count` mode does not remove the record**: its person corrects it with the normal correction.
- **Not held** (`NOT_REVIEWED`): preferences, material requests and stock counts (already decided on their own pages),
  sending reports. `OFFICE_ONLY` writes are refused to site roles at once instead of queued.
- **Same entry twice** within 10 minutes answers the first one, unless the person says it is another (`is_another`).
- **Checks** (AIC-03's, run here because only the connector gets `said`, the person's own words as the host passes them):
  refused: a worked-out quantity, a near-duplicate new material, a wrong shape, a place not theirs. Flagged for the
  reviewer: a number not in their words, a material they did not name, a supplier close to a listed one. The words come
  through the host's model, so a flag helps the reviewer; it proves nothing.
- **Card**: `ui://mesiri/entry-card-v1.html` (`card.py`, MCP Apps; ChatGPT reads the same). Hosts that draw none get the
  same in words. Change the page: raise the number in its address.
- **More tools**: `my_entries`, `withdraw_entry`, `add_entry_photo` (ChatGPT hands over the file; fetched only from
  `*.oaiusercontent.com`, https, no redirects, shrunk to 700 KB). Elsewhere the card links to the entry, with Add photo.
  An expense's photo becomes its bill on Accept; other entries keep theirs. Four ready-made prompts.
- **Where**: `ai_connector/entries.py`, `entries_router.py` (`/ai-entries`), `card.py`, `photos.py`; backend
  `domains/ai_entries/`, migration 0570 (one new table, RLS); inbox kind `ai_entry`; dashboard Approvals and AI apps
  (`components/ai-entry-sheet.tsx`, `lib/ai-entries.ts`).
- **Rollback**: set the company to "Count at once" for the old behaviour; or revert the code and `alembic downgrade
  0569`. **First accept or send back what is pending: the downgrade drops the table, and held entries are nowhere else.**

## What a host's model is told

`initialize` returns short `instructions` (in `mcp.py`): what Mesiri is, start from `list_projects`, answer in their
language, no ids, no made-up figures; before a save, say what will be saved and wait for a yes; save only the number
and unit they said; find the material / site / worker / vendor first and never add a near duplicate; saved text in
English; structural answers end with "a structural engineer must check it on site". Tool descriptions are
`ALLOWED`'s own, without v3's Save-card words.

## Going live

1. **Deploy** (automatic on push to `main`): migrations 0567 and 0568 run, and the step "AI connector switch" writes
   `MESIRI_AI_CONNECTOR=on` into `/opt/mesiri/.env` before the restart. (Off: repository variable
   `MESIRI_AI_CONNECTOR` = `off`, then deploy.) `MESIRI_PUBLIC_API_URL` / `MESIRI_DASHBOARD_URL` only if not the
   defaults `https://api.whatsapp.mesiri.ai` / `https://app.whatsapp.mesiri.ai`.
2. **Per company:** on for every company (V1 default; migration 0569 added it to stored lists). To stop one company:
   control panel → the company → Modules → AI apps off.
3. **Try it** with the address `https://api.whatsapp.mesiri.ai/mcp`: Claude (Customize → Connectors → + Add → Add
   custom connector), ChatGPT (chatgpt.com/plugins → + → Add custom MCP server, OAuth), Gemini CLI (below).

**Rollback:** the variable `off` + deploy, or `MESIRI_AI_CONNECTOR=off` in the `.env` + restart (every path 404s);
per company, the module off; one person, Disconnect. Full: revert the code; the tables are additive (or
`alembic downgrade 0566`, which relabels AI-app activity rows "web").

## Publishing: so anyone can find it in the app (ops, not code)

> **ChatGPT started 29 Dec 2026: the steps are in [chatgpt-listing.md](../ops/chatgpt-listing.md)**, the package, pages and
> test cases in `tools/chatgpt-plugin/`. For it the connector now labels every write *destructive* unless it only adds a
> record, marks the tools that message people, says that payment tools move no money, and **leaves GSTIN, PAN and bank
> numbers out of every looked-up answer** (`mcp.py` `without_private`).
> The main way in for site engineers is to be the AI app, not WhatsApp (Ilan, 29 Dec 2026).

Without publishing, anyone can still add Mesiri by pasting the address (steps above; Settings → AI apps shows them).
Publishing puts Mesiri in each app's own list, one click to add. Checked against the apps' docs on 29 Nov 2026:

| | Claude: Connectors Directory | ChatGPT: plugins (Apps) | Gemini CLI: extensions gallery |
|---|---|---|---|
| Where | claude.ai/directory/manage → Submit new → MCP connector (a paid plan; on Team/Enterprise an Owner) | platform.openai.com/plugins → upload, "With MCP" → submit → Publish after approval | No submission: a public GitHub repo with `gemini-extension.json` at its root, topic `gemini-cli-extension`, a tagged release; indexed daily |
| Needs from us | Privacy policy URL, support contact, documentation URL, icon, use cases, data-handling answers; a test account if Anthropic asks for Verified review | OpenAI organization identity verification; privacy policy, terms and support URLs; domain check (`MESIRI_OPENAI_APPS_CHALLENGE` → `/.well-known/openai-apps-challenge`, served); 5 positive + 3 negative test cases and a demo recording; a reviewer account without 2-step sign-in | A public repo (this one is private): copy `tools/gemini-extension/gemini-extension.json` to its root |
| Already done in code | Every tool has a `title` and `readOnlyHint` / `destructiveHint`; OAuth 2.1 with dynamic registration; https | OAuth with dynamic registration (`dcr`); annotations match behaviour (reads read only, writes not) | The manifest |

**Public pages (1 Jan 2027):** https://mesiri.ai/privacy, /terms and /support; support email hello@mesiri.ai.
**Missing before the ChatGPT listing:** a **test company with a reviewer login** (WhatsApp-code login needs a phone: the reviewer needs a password
login). These are company tasks, not code.

Unconfirmed: ChatGPT's exact OAuth return address (its domains are allowed whole); whether the consumer Gemini app
takes custom MCP servers; Gemini Enterprise's return address (`MESIRI_AI_CONNECTOR_REDIRECT_HOSTS`). Gemini CLI was
replaced by Antigravity CLI for free and Google One users on 18 Jun 2026 (per geminicli.com); paid users keep it.

## Not verified / known gaps

- **Not yet run against a live ChatGPT, Claude or Gemini**: only against the spec and in-process tests (and a real
  Postgres: sign-in, a read, a save, the Activity log row, another company's project refused).
- **Gemini app (consumer)**: not confirmed it takes custom MCP connectors. Gemini CLI does (remote HTTP + OAuth).
  Gemini Enterprise's redirect host is not known yet (`MESIRI_AI_CONNECTOR_REDIRECT_HOSTS`).
- **Registration is open** (as the hosts require) and not rate limited; the redirect-host list is what stops a
  stranger's site from receiving a code. A security review before switching on for customers is recommended.
- No CORS on `/mcp` (Claude and ChatGPT call from their servers; a browser-based MCP inspector will not work).
- Every call is in the server log (`ai_connector.call client= user= org= tool= status=`); changes are also in the
  company's Activity log as "AI app" (reads are not, as on the web).
- The host's model is not ours: wording and language are its own. The data it reads is the API's, unchanged.

## Next

- AIC-04: the directory listings (company tasks above).
- Try AIC-06 live in ChatGPT and Claude: the card and ChatGPT's file hand-over follow their documents and are tested
  against a stand-in host only.
- Photos from Claude: MCP has no file upload the hosts share yet, so it goes by the link.
