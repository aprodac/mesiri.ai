"""AIC-01: Mesiri in ChatGPT, Claude and Gemini, as one remote MCP server.

The tools are v3's own (``agent_api.tools.ALLOWED``): the dashboard's API routes, called as the person who signed
in, so the API applies the same role, project / site and company checks as on the dashboard. Read only in this
version: only the ``GET`` routes are tools. Sign-in is OAuth 2.1 (PKCE, dynamic client registration), with the
consent on the dashboard. Design: docs/architecture/ai-connector.md.

Off until ``MESIRI_AI_CONNECTOR=on`` (every path answers 404), and then only for a company whose ``ai_apps``
module is switched on in the control panel.
"""
