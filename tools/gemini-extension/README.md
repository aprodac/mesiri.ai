# Mesiri for Gemini CLI (AIC-01)

**Use it now:** put the same `mcpServers` entry in `~/.gemini/settings.json` (or copy this folder to
`~/.gemini/extensions/mesiri/`), then run `/mcp auth mesiri` in Gemini CLI: a browser opens on Mesiri's sign-in,
you allow it, and Gemini can look things up and record updates as you.

**Gallery listing / `gemini extensions install <github url>`:** Gemini CLI needs `gemini-extension.json` at the root
of a public repo (this repo is private). Copy this file to the root of a public repo, add the GitHub topic
`gemini-cli-extension` and tag a release; the gallery indexes it daily.

Needs `MESIRI_AI_CONNECTOR=on` on the server and the "AI apps" module for the company. Design and publishing:
[docs/architecture/ai-connector.md](../../docs/architecture/ai-connector.md). Not yet tried against a live Gemini CLI.
