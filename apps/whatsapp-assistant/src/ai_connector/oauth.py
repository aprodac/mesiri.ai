"""AIC-01: the OAuth pieces that need no database: switches, PKCE, tokens, redirect checks.

Tokens:

- **access token**: a JWT signed with the app's key, ``aud = mesiri-mcp``, one hour, naming the grant (``gid``).
  Every dashboard route decodes tokens without an audience, and PyJWT refuses a token that has one, so this token
  opens ``/mcp`` and nothing else. ``/mcp`` also checks the grant is not revoked, on every call.
- **refresh token** and **sign-in code**: random, kept only as a SHA-256 hash. A refresh token is replaced each time
  it is used (rotation); a code works once, for 5 minutes.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import jwt

AUDIENCE = "mesiri-mcp"
SCOPE_READ = "read"
SCOPE_WRITE = "write"
#: Read first (approved 29 Nov 2026: "build it with read-only first"), then writes the same day (AIC-02: "now write
#: power also"). A grant made before writes keeps "read" until the person connects again.
SUPPORTED_SCOPES = (SCOPE_READ, SCOPE_WRITE)
GRANT_SCOPE = f"{SCOPE_READ} {SCOPE_WRITE}"
ACCESS_MINUTES = 60
CODE_MINUTES = 5
DEFAULT_PUBLIC_API_URL = "https://api.whatsapp.mesiri.ai"
DEFAULT_DASHBOARD_URL = "https://app.whatsapp.mesiri.ai"
#: Where an AI app may send the person back after sign-in. Open registration lets anyone register an app, so the
#: hosts are limited to the AI apps themselves (and this computer, for Gemini CLI / Claude Code). More, without a
#: code change: ``MESIRI_AI_CONNECTOR_REDIRECT_HOSTS`` (comma separated).
#: Claude's is confirmed (https://claude.ai/api/mcp/auth_callback); ChatGPT's exact one is not published, so its own
#: domains are allowed whole (a refused one is in the log: ``ai_connector.register``).
DEFAULT_REDIRECT_HOSTS = ("chatgpt.com", "openai.com", "claude.ai", "claude.com")


def enabled() -> bool:
    return (os.environ.get("MESIRI_AI_CONNECTOR") or "").strip().lower() in ("on", "1", "true", "yes")


def public_api_url() -> str:
    return (os.environ.get("MESIRI_PUBLIC_API_URL") or DEFAULT_PUBLIC_API_URL).rstrip("/")


def dashboard_url() -> str:
    return (os.environ.get("MESIRI_DASHBOARD_URL") or DEFAULT_DASHBOARD_URL).rstrip("/")


def redirect_hosts() -> tuple[str, ...]:
    extra = [h.strip().lower() for h in (os.environ.get("MESIRI_AI_CONNECTOR_REDIRECT_HOSTS") or "").split(",")]
    return (*DEFAULT_REDIRECT_HOSTS, *(h for h in extra if h))


def redirect_allowed(uri: str) -> bool:
    """https on an AI app's host (or a subdomain of one), or http on this computer (a CLI's local callback)."""
    try:
        parts = urlsplit(uri)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if not host or parts.fragment or parts.username or parts.password:
        return False
    if host in ("localhost", "127.0.0.1", "::1"):
        return parts.scheme in ("http", "https")
    if parts.scheme != "https":
        return False
    return any(host == h or host.endswith("." + h) for h in redirect_hosts())


def redirect_host(uri: str) -> str:
    return (urlsplit(uri).hostname or "").lower()


def new_secret(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def pkce_matches(verifier: str, challenge: str) -> bool:
    """S256 only (OAuth 2.1): base64url(sha256(verifier)), no padding."""
    if not verifier or not challenge or not 43 <= len(verifier) <= 128:
        return False
    made = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return secrets.compare_digest(made, challenge)


def code_expiry(now: datetime | None = None) -> datetime:
    return (now or datetime.now(UTC)) + timedelta(minutes=CODE_MINUTES)


def access_token(grant: dict[str, Any], now: datetime | None = None) -> str:
    from mesiri.domains.identity.auth_service import ALGORITHM, SECRET_KEY

    issued = now or datetime.now(UTC)
    claims = {
        "sub": str(grant["user_id"]),
        "org": str(grant["organization_id"]),
        "gid": str(grant["id"]),
        "cid": str(grant["client_id"]),
        "scope": str(grant.get("scope") or SCOPE_READ),
        "aud": AUDIENCE,
        "iss": public_api_url(),
        "iat": issued,
        "exp": issued + timedelta(minutes=ACCESS_MINUTES),
    }
    return jwt.encode(claims, SECRET_KEY, algorithm=ALGORITHM)


def read_access_token(token: str) -> dict[str, Any] | None:
    """The claims of a valid connector token, or None (expired, wrong key, no or another audience)."""
    from mesiri.domains.identity.auth_service import ALGORITHM, SECRET_KEY

    try:
        claims = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], audience=AUDIENCE)
    except jwt.PyJWTError:
        return None
    return claims if claims.get("gid") and claims.get("sub") and claims.get("org") else None


def read_dashboard_token(token: str) -> dict[str, Any] | None:
    """The claims of the person's own dashboard login (consent and the AI apps list), or None.

    Not a sample-company token (``sandbox``), and never a connector token: an AI app cannot approve another one."""
    from mesiri.domains.identity.auth_service import ALGORITHM, SECRET_KEY

    try:
        claims = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    if claims.get("sandbox") or not claims.get("sub") or not claims.get("org"):
        return None
    return claims


def authorization_server_metadata() -> dict[str, Any]:
    base = public_api_url()
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "revocation_endpoint": f"{base}/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": list(SUPPORTED_SCOPES),
        "service_documentation": f"{dashboard_url()}/settings/ai-apps",
    }


def protected_resource_metadata() -> dict[str, Any]:
    base = public_api_url()
    return {
        "resource": f"{base}/mcp",
        "authorization_servers": [base],
        "scopes_supported": list(SUPPORTED_SCOPES),
        "bearer_methods_supported": ["header"],
        "resource_name": "Mesiri",
    }
