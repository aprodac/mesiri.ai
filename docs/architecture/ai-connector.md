# Mesiri in ChatGPT, Claude and Gemini: one MCP connector (AIC-01)

> Asked 29 Nov 2026: "build a proper MCP or connector or plugin for ChatGPT, Gemini and Claude so that users can
> update through that". Plan approved in session the same day: **"approved, build it with read-only first"**.
> **Status: built, read only, off until switched on** (see *Going live*). Writes are AIC-02.

## In one line

One **remote MCP server** that Claude, ChatGPT and Gemini all connect to. Its tools are **v3's own**: the GET
routes of `agent_api/tools.py` `ALLOWED` (58 today), built by v3's own `build_tools` from the app's OpenAPI document.
Every call is made **as the signed-in person**, in process, so the dashboard API's role, project / site access and
company checks decide what they see. No new business logic, no workflow, no copy of the tool list.

```
ChatGPT / Claude / Gemini --POST /mcp (Bearer, aud=mesiri-mcp)--> ai_connector/mcp.py
     initialize | tools/list (GET routes of ALLOWED, readOnlyHint) | tools/call
        -> grant checked (not revoked, person active in that company, module "ai_apps" on)
        -> agent_api.client.ApiClient(person, app=this app)   # 5-minute dashboard token, no network hop
        -> the dashboard's own route -> JSON back as the tool's text
```

## Where it lives

| Piece | File |
|---|---|
| Switches, PKCE, tokens, redirect hosts, discovery documents | `apps/whatsapp-assistant/src/ai_connector/oauth.py` |
| OAuth endpoints, consent API, Settings → AI apps API | `apps/whatsapp-assistant/src/ai_connector/router.py` |
| `/mcp` (Streamable HTTP, stateless JSON) | `apps/whatsapp-assistant/src/ai_connector/mcp.py` |
| Clients, codes, grants (Postgres + in-memory twin for tests) | `apps/whatsapp-assistant/src/ai_connector/store.py` |
| Tables `oauth_clients`, `oauth_grants` (RLS by company), `oauth_codes` | `backend/migrations/versions/0567_ai_connector_oauth.py` (additive) |
| Module `ai_apps` (off unless switched on) | `backend/src/mesiri/domains/organizations/settings.py` `MODULES` |
| Mounted on the live app | `apps/whatsapp-assistant/src/runtime/lifecycle.py` |
| Consent page `/connect`, Settings → AI apps `/settings/ai-apps`, login `?next=` | `apps/dashboard/src/pages/ConnectPage.tsx`, `AiAppsPage.tsx`, `lib/ai-apps.ts`, `lib/api.ts` |
| Gemini CLI extension | `tools/gemini-extension/` |
| Tests | `apps/whatsapp-assistant/tests/unit/test_ai_connector_aic01.py` (46), `tests/integration/test_ai_connector_postgres.py` (2) |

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

## What a host's model is told

`initialize` returns short `instructions` (in `mcp.py`): what Mesiri is, **read only, so updates still go on WhatsApp
or the web app**, start from `list_projects`, answer in their language, no ids, no made-up figures, structural answers
end with "a structural engineer must check it on site". Tool descriptions are `ALLOWED`'s own.

## Going live (ops)

1. Deploy (migration 0567 runs by itself; nothing answers yet).
2. Set `MESIRI_AI_CONNECTOR=on` in `/opt/mesiri/.env` (and `MESIRI_PUBLIC_API_URL` / `MESIRI_DASHBOARD_URL` if not
   the defaults `https://api.whatsapp.mesiri.ai` / `https://app.whatsapp.mesiri.ai`), restart.
3. Control panel → the company → Modules → switch on **AI apps** (test companies first).
4. Try it: Claude (Settings → Connectors → Add custom connector → `https://api.whatsapp.mesiri.ai/mcp`), ChatGPT
   (developer mode → create connector, OAuth), Gemini CLI (`tools/gemini-extension`).

**Rollback:** `MESIRI_AI_CONNECTOR` off + restart (every path 404s); per company, the module off. Full: revert the
code; the three tables are additive and can stay (or `alembic downgrade 0566`).

## Not verified / known gaps

- **Not yet run against a live ChatGPT, Claude or Gemini**: only against the spec and in-process tests. The exact
  callback URLs each host uses are the ones known to us (Claude `https://claude.ai/api/mcp/auth_callback`, ChatGPT
  `https://chatgpt.com/connector_platform_oauth_redirect`); a different one is refused at registration and needs
  adding to the list.
- **Gemini app (consumer)**: not confirmed it takes custom MCP connectors. Gemini CLI does (remote HTTP + OAuth).
  Gemini Enterprise's redirect host is not known yet (`MESIRI_AI_CONNECTOR_REDIRECT_HOSTS`).
- **Registration is open** (as the hosts require) and not rate limited; the redirect-host list is what stops a
  stranger's site from receiving a code. A security review before switching on for customers is recommended.
- No CORS on `/mcp` (Claude and ChatGPT call from their servers; a browser-based MCP inspector will not work).
- Calls are logged (`ai_connector.call client= user= org= tool= status=`), not in the company's Activity log (reads
  are not logged there; writes, in AIC-02, will be by the API's own recorder).
- The host's model is not ours: wording and language are its own. The data it reads is the API's, unchanged.

## Next: writes (AIC-02)

Updates through the same tools (`POST` / `PATCH` routes of `ALLOWED`), the host's own approve dialog in place of the
Save card, `destructiveHint` on writes, `confirm_line` kept, idempotency keys, and the guards v3's `agent.py` applies
around a write (material check, numbers said, no duplicate vendor) moved where both can use them. Needs a decision on
how much of v3's office rules run for a host's model.
