# Mesiri in ChatGPT, Claude and Gemini: one MCP connector (AIC-01, plan)

> Asked 29 Nov 2026: "build a proper MCP or connector or plugin for ChatGPT, Gemini and Claude so
> that users can update through that". **Status: plan, waiting for Ilan's approval** (CLAUDE.md
> stop rule 5: it adds a login method and tokens. Stop rule 1: it may touch a shared component).

## The idea in one line

One **remote MCP server** that Claude, ChatGPT and Gemini all connect to. Its tools are **the same
dashboard API routes the WhatsApp v3 agent already uses** (`agent_api/tools.py` `ALLOWED`, 134
routes). Calls are made **as the signed-in person**, so the API runs the same role, project/site and
company checks it runs for the dashboard. That means no new business logic, no second "assistant",
and no new workflow. It is v3's hands with a different head.

```
ChatGPT / Claude / Gemini  --(MCP over HTTPS, OAuth bearer)-->  /mcp on the Mesiri API
      tools/list   -> built from ALLOWED + the OpenAPI document (same code as v3: tools.py)
      tools/call   -> GET runs at once; POST/PATCH = a write: the host asks the person to approve it
                      -> ApiClient as that person -> the dashboard's own route
```

## Why one server serves all three

| Host | How a user adds it | What it needs from us |
|---|---|---|
| **Claude** (claude.ai, Desktop, mobile, Claude Code) | Settings → Connectors → Add custom connector → paste URL. Later: listed in the connector directory | Remote MCP (Streamable HTTP) + OAuth 2.1 with dynamic client registration |
| **ChatGPT** | Settings → Apps / Connectors (developer mode) → paste URL. Later: published as an app (Apps SDK) | The same MCP server + OAuth. Optional Apps SDK widgets for cards |
| **Gemini** | Gemini CLI / Gemini Code Assist: a `gemini-extension.json` pointing at the URL. Gemini Enterprise: add an MCP server | The same server. **Not verified:** whether the consumer Gemini app takes custom MCP connectors today. Check before promising it to customers |

The "plugin" for each one is a thin wrapper: a URL plus a listing (name, icon, description). The
server is the product.

## Scope (V1)

- **Read:** "what happened at Kakkanad today", "stock of cement", "my open requests", "labour this week".
- **Update:** daily report lines, material receipts / requests, issues, expenses, attendance. Exactly
  what v3 can do, through the same routes.
- **Out of V1:** photos and voice (hosts send text; photos stay on WhatsApp), Apps SDK widgets,
  directory or store listings (an ops task after it is live).

## Keeping the basics (assistant-v3.md, "The basics")

| Basic | How the connector holds it |
|---|---|
| 3: "saved" only when saved | A write tool returns the API's real result (id + link), never "prepared" text |
| Confirm before saving | Write tools are marked non-read-only / destructive, so each host shows its own approve dialog. They also take `confirm_line`, as on v3 |
| 4, 5: never change their data, no duplicates | Same API, same idempotency key per call, same material check (`material_said`) |
| 9: no internal things | Errors go back as the API's plain message. No stack traces |
| Access | The OAuth token is the person's own: user, org, role. Tenant isolation is the API's, unchanged |

## Work

**Backend (security-sensitive, so it needs approval)**
- OAuth 2.1 authorization server inside the API: `/.well-known/oauth-authorization-server`,
  `/.well-known/oauth-protected-resource`, `/oauth/register` (dynamic client registration), `/oauth/authorize`
  (PKCE S256 only), `/oauth/token` (code + refresh), `/oauth/revoke`.
- Sign-in on the authorize step reuses the dashboard login (phone code / password). A consent page
  shows "ChatGPT wants to read and update Mesiri as <name> at <company>".
- Access tokens: short-lived (1 h), with an `aud=mcp` claim, so a connector token is refused by the
  dashboard routes that are not on `ALLOWED`. Refresh tokens are hashed at rest and revocable.
- **Additive migration only:** `oauth_clients`, `oauth_grants` (hashed refresh tokens,
  user/org, client, scopes, last used, revoked_at).
- Company setting `ai_connectors_enabled`, **off by default**, plus a global env switch (same
  pattern as SA-16: nothing answers until it is turned on).

**MCP server**
- `/mcp` (Streamable HTTP, official `mcp` Python SDK), mounted in the API app.
- Tool list from `agent_api.tools.build_tools(ALLOWED, openapi)`. **Reuse, not a copy.** This means
  the tool builder moves out of `apps/whatsapp-assistant` into a package both can import (or the
  API imports it). Moving it touches a shared component, so it needs approval.
- `SOP.md`'s record-keeping rules go into the server `instructions` field, so every host's model gets
  the same office rules.
- Audit: every call is logged as "<person> via ChatGPT/Claude/Gemini" in the activity log.

**Dashboard**
- Settings → "AI apps": a "Connect" URL to copy, the list of connected apps, last used, **Disconnect**.
- Consent page (above).

**Docs / listings**
- `docs/guides/connect-chatgpt-claude-gemini.md`, a Gemini CLI extension file, Learn Mesiri page.

## Risks

- **New way in to every company's data.** That is why it ships off, is scoped to `ALLOWED`, uses
  short tokens and revocation, and has a full audit trail. It needs a security review before it is
  turned on.
- **The host's model is not ours.** ChatGPT or Gemini may not follow `SOP.md` as well as our model
  does. The API checks still hold, but wording and language are out of our control. The host's
  approve-dialog replaces our Save card.
- **Prompt injection** from tool results (for example a vendor name that is really an instruction).
  This is the same exposure as v3. Write approval stays with the person.
- Gemini consumer-app support is not confirmed (see the table).

## Testing

Unit tests: OAuth flows (PKCE, wrong verifier, expired code, refresh rotation, revoke), tenant
isolation (a token from company A on company B's project gives 403/404), the `aud` claim refused
outside `ALLOWED`, and a write that has no approval. MCP conformance with MCP Inspector. A live run
from each of Claude, ChatGPT developer mode and Gemini CLI against a test company. Full CLAUDE.md
verification before push.

## Rollback

Turn it off with the env switch (every `/mcp` and `/oauth` path answers 404), or turn
`ai_connectors_enabled` off for a company. To revoke everyone, mark all grants revoked. To remove it
fully, revert the code. The tables are additive, so they can stay.

## Labour isolation

Labour and attendance are reached only through their existing routes on `ALLOWED`. Nothing in
Labour, Payroll or Workforce changes.

## Success criteria

A tester at the test company adds the URL in Claude and in ChatGPT, signs in, asks "what happened
today", records "50 bags cement came at Kakkanad", approves, and sees the line on the dashboard
under their own name. Disconnecting in Settings stops the next call.

## Decisions needed (Ilan)

1. Approve the OAuth / token design (stop rule 5).
2. Approve moving the v3 tool builder to a shared place (stop rule 1).
3. Should updates be allowed from day one, or read-only first for a week?
4. Who may connect: everyone, or admins/engineers only? Which plans?
