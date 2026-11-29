# Mesiri for Gemini CLI (AIC-01)

Copy this folder to `~/.gemini/extensions/mesiri/` (or put the same `mcpServers` entry in `~/.gemini/settings.json`).
Then in Gemini CLI run `/mcp auth mesiri`: a browser opens on Mesiri's sign-in, you allow it, and Gemini can look
things up as you. Read only.

The server must have `MESIRI_AI_CONNECTOR=on`, and your company the "AI apps" module. How it works:
[docs/architecture/ai-connector.md](../../docs/architecture/ai-connector.md). Not yet tried against a live Gemini CLI.
