# Getting Mesiri listed in ChatGPT (AIC-04)

> Started 29 Dec 2026 (Ilan: "Start ChatGPT listing"). Why: a connector people add themselves works in ChatGPT on the web
> only; site engineers use phones, and plugins from the directory are available on mobile (OpenAI's docs, read 29 Dec 2026).
> Not confirmed: which ChatGPT plans can use a listed plugin with sign-in and writes.

Everything the listing needs is in `tools/chatgpt-plugin/`: `publisher.json` (the facts), `pages/` (privacy, terms, help),
`package/` (listing text, test cases, icon) and `build.py`, which refuses to publish while a fact is missing.

## 1. Facts and pages

1. Fill in `publisher.json`. **Promises to be sure of before writing them down:** `deletion_days` (deleting a company
   removes its database records; **its stored photos and documents are not removed by that step**, so someone must delete
   them by hand), `hosting_location`, and the `service_providers`
   list. **Decided 29 Dec 2026 (Ilan: "leave all four in"):** Gemini, DeepSeek, Sarvam and ElevenLabs are all named, so
   it is confirmed. Photos are on our own server (`/health`), so Cloudflare is not. A new provider, or moving photos to
   R2, means a new version of the policy.
2. Read the drafts: `python3 tools/chatgpt-plugin/build.py --draft /tmp/legal`. Have a lawyer check privacy and terms.
3. `python3 tools/chatgpt-plugin/build.py --site <mesiri_website checkout>`, then build, commit and push that repository
   (`aprodac/mesiri_website`). They open at `https://mesiri.ai/privacy`, `/terms` and `/support`, with no sign-in.

**Published 1 Jan 2027** (facts and address approved by Ilan; website commit `5998c7d`). **Not done: a lawyer's check.** The
policy gives no number of days for server logs, because what the server keeps is not checked. It promises deletion within 30
days of a company asking, photos and documents included, so someone must delete those by hand. It also covers the website's
own trackers: change it when `tracking` in the website's `content/site.ts` changes.

## 2. The reviewer's company (control panel)

1. Create a company, e.g. "Mesiri Review", **active, not a trial**. Its admin: "Reviewer", an email and a new strong
   password, and **no WhatsApp number** for anyone in it (nobody can get a message, no code is asked for).
2. Its settings: `demo_company` on. Then **Reset demo**: Green Villa and Lake View Apartments with two weeks of records.
3. Check: sign in at `https://app.whatsapp.mesiri.ai/login`, Email tab.
4. Reset it just before submitting, so the records are recent. **Not during the review**: a reset ends the reviewer's
   connection. The password goes only into OpenAI's Review details form, never in the ZIP or this repository.

## 3. Video

On a computer, connect the reviewer's account in ChatGPT and record the five positive cases of `package/plugin.json` and
one refusal. Record a case on a phone if it is possible before listing. Put the link in `demo_recording_url`, run
`build.py` again: it writes `dist/mesiri-chatgpt-plugin.zip`.

## 4. Submit (platform.openai.com/plugins)

1. Verify the business in organization settings. The project must not use EU data residency.
2. Upload the ZIP. Under MCPs, Connect: it shows a domain token. Set it as `MESIRI_OPENAI_APPS_CHALLENGE` in
   `/opt/mesiri/.env`, restart, and check `https://api.whatsapp.mesiri.ai/.well-known/openai-apps-challenge` shows it.
3. Sign in as the reviewer when asked, wait for the tool scan, copy any issue back to Claude to fix.
4. Review details: login address, email, password, "Email tab; no code needed". Submit. When approved, Publish.

If the form asks why a tool has its label: *read only* tools only fetch the company's records; *not destructive* tools only
add a record; every other write changes, cancels, decides or pays, so it is marked destructive; only sending a report and
adding a person by phone number reach someone outside (`ai_connector/mcp.py` `ONLY_ADDS`, `REACHES_OUT`).

## After it is listed

OpenAI rescans the tools daily. A new or changed tool is held until it passes; a new writing tool is labelled destructive
until it is put in `ONLY_ADDS`. New listing text needs a higher `version` in `plugin.json` and a new review.
