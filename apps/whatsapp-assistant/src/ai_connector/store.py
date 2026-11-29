"""AIC-01: where AI apps, sign-in codes and grants are kept (migration 0567).

``PostgresConnectorStore`` is the real one; ``MemoryConnectorStore`` the same behaviour in memory, for tests.
Each method opens and closes its own short transaction, so nothing is held open while ``/mcp`` calls the API.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol

import sqlalchemy as sa


class ConnectorStore(Protocol):
    async def add_client(self, client_id: str, name: str, redirect_uris: list[str]) -> None: ...
    async def client(self, client_id: str) -> dict[str, Any] | None: ...
    async def user(self, user_id: str) -> dict[str, Any] | None: ...
    async def add_grant(self, organization_id: str, user_id: str, client_id: str, scope: str) -> str: ...
    async def add_code(self, code_hash: str, grant_id: str, redirect_uri: str, challenge: str,
                       expires_at: datetime) -> None: ...
    async def take_code(self, code_hash: str) -> dict[str, Any] | None: ...
    async def set_refresh(self, grant_id: str, refresh_hash: str) -> None: ...
    async def grant_by_refresh(self, refresh_hash: str) -> dict[str, Any] | None: ...
    async def grant(self, grant_id: str) -> dict[str, Any] | None: ...
    async def touch(self, grant_id: str) -> None: ...
    async def revoke(self, grant_id: str, user_id: str | None = None) -> bool: ...
    async def grants_of(self, user_id: str) -> list[dict[str, Any]]: ...


_GRANT_SELECT = """
    SELECT g.id::text AS id, g.organization_id::text AS organization_id, g.user_id::text AS user_id,
           g.client_id, g.scope, g.created_at, g.last_used_at, g.revoked_at, c.client_name,
           u.role::text AS role, u.full_name, u.status AS user_status,
           u.organization_id::text AS user_organization_id
      FROM oauth_grants g
      JOIN oauth_clients c ON c.client_id = g.client_id
      JOIN users u ON u.id = g.user_id
"""


class PostgresConnectorStore:
    def __init__(self, database: Any) -> None:
        self._db = database

    async def _rows(self, sql: str, **params: Any) -> list[dict[str, Any]]:
        async with self._db.transaction() as conn:
            result = await conn.execute(sa.text(sql), params)
            return [dict(r._mapping) for r in result] if result.returns_rows else []

    async def add_client(self, client_id: str, name: str, redirect_uris: list[str]) -> None:
        await self._rows(
            "INSERT INTO oauth_clients (client_id, client_name, redirect_uris) "
            "VALUES (:cid, :name, CAST(:uris AS jsonb))",
            cid=client_id, name=name, uris=json.dumps(redirect_uris))

    async def client(self, client_id: str) -> dict[str, Any] | None:
        rows = await self._rows(
            "SELECT client_id, client_name, redirect_uris FROM oauth_clients WHERE client_id = :cid", cid=client_id)
        return rows[0] if rows else None

    async def user(self, user_id: str) -> dict[str, Any] | None:
        rows = await self._rows(
            "SELECT u.id::text AS id, u.organization_id::text AS organization_id, u.role::text AS role, "
            "u.full_name, u.status, o.name AS organization_name FROM users u "
            "LEFT JOIN organizations o ON o.id = u.organization_id WHERE u.id = CAST(:uid AS uuid)", uid=user_id)
        return rows[0] if rows else None

    async def add_grant(self, organization_id: str, user_id: str, client_id: str, scope: str) -> str:
        rows = await self._rows(
            "INSERT INTO oauth_grants (organization_id, user_id, client_id, scope) "
            "VALUES (CAST(:org AS uuid), CAST(:uid AS uuid), :cid, :scope) RETURNING id::text AS id",
            org=organization_id, uid=user_id, cid=client_id, scope=scope)
        return str(rows[0]["id"])

    async def add_code(self, code_hash: str, grant_id: str, redirect_uri: str, challenge: str,
                       expires_at: datetime) -> None:
        await self._rows(
            "INSERT INTO oauth_codes (code_hash, grant_id, redirect_uri, code_challenge, expires_at) "
            "VALUES (:h, CAST(:gid AS uuid), :uri, :ch, :exp)",
            h=code_hash, gid=grant_id, uri=redirect_uri, ch=challenge, exp=expires_at)

    async def take_code(self, code_hash: str) -> dict[str, Any] | None:
        # Used once: the UPDATE marks it, so a second exchange of the same code finds nothing.
        rows = await self._rows(
            "UPDATE oauth_codes SET used_at = now() WHERE code_hash = :h AND used_at IS NULL "
            "RETURNING grant_id::text AS grant_id, redirect_uri, code_challenge, expires_at", h=code_hash)
        return rows[0] if rows else None

    async def set_refresh(self, grant_id: str, refresh_hash: str) -> None:
        await self._rows("UPDATE oauth_grants SET refresh_hash = :h, last_used_at = now() "
                         "WHERE id = CAST(:gid AS uuid)", h=refresh_hash, gid=grant_id)

    async def grant_by_refresh(self, refresh_hash: str) -> dict[str, Any] | None:
        rows = await self._rows(_GRANT_SELECT + " WHERE g.refresh_hash = :h", h=refresh_hash)
        return rows[0] if rows else None

    async def grant(self, grant_id: str) -> dict[str, Any] | None:
        try:
            uuid.UUID(grant_id)
        except ValueError:
            return None
        rows = await self._rows(_GRANT_SELECT + " WHERE g.id = CAST(:gid AS uuid)", gid=grant_id)
        return rows[0] if rows else None

    async def touch(self, grant_id: str) -> None:
        # At most one write a minute per grant, however many calls the AI app makes.
        await self._rows("UPDATE oauth_grants SET last_used_at = now() WHERE id = CAST(:gid AS uuid) "
                         "AND (last_used_at IS NULL OR last_used_at < now() - interval '1 minute')", gid=grant_id)

    async def revoke(self, grant_id: str, user_id: str | None = None) -> bool:
        try:
            uuid.UUID(grant_id)
        except ValueError:
            return False
        sql = ("UPDATE oauth_grants SET revoked_at = now(), refresh_hash = NULL WHERE id = CAST(:gid AS uuid) "
               "AND revoked_at IS NULL")
        if user_id is None:
            return bool(await self._rows(sql + " RETURNING id", gid=grant_id))
        return bool(await self._rows(sql + " AND user_id = CAST(:uid AS uuid) RETURNING id",
                                     gid=grant_id, uid=user_id))

    async def grants_of(self, user_id: str) -> list[dict[str, Any]]:
        return await self._rows(
            _GRANT_SELECT + " WHERE g.user_id = CAST(:uid AS uuid) AND g.revoked_at IS NULL "
            "ORDER BY g.created_at DESC", uid=user_id)


class MemoryConnectorStore:
    """The same rules in memory (tests)."""

    def __init__(self) -> None:
        self.clients: dict[str, dict[str, Any]] = {}
        self.users: dict[str, dict[str, Any]] = {}
        self.grants: dict[str, dict[str, Any]] = {}
        self.codes: dict[str, dict[str, Any]] = {}

    async def add_client(self, client_id: str, name: str, redirect_uris: list[str]) -> None:
        self.clients[client_id] = {"client_id": client_id, "client_name": name, "redirect_uris": list(redirect_uris)}

    async def client(self, client_id: str) -> dict[str, Any] | None:
        return self.clients.get(client_id)

    async def user(self, user_id: str) -> dict[str, Any] | None:
        return self.users.get(user_id)

    async def add_grant(self, organization_id: str, user_id: str, client_id: str, scope: str) -> str:
        gid = str(uuid.uuid4())
        self.grants[gid] = {"id": gid, "organization_id": organization_id, "user_id": user_id,
                            "client_id": client_id, "scope": scope, "refresh_hash": None,
                            "created_at": datetime.now(UTC), "last_used_at": None, "revoked_at": None}
        return gid

    async def add_code(self, code_hash: str, grant_id: str, redirect_uri: str, challenge: str,
                       expires_at: datetime) -> None:
        self.codes[code_hash] = {"grant_id": grant_id, "redirect_uri": redirect_uri,
                                 "code_challenge": challenge, "expires_at": expires_at, "used_at": None}

    async def take_code(self, code_hash: str) -> dict[str, Any] | None:
        row = self.codes.get(code_hash)
        if row is None or row["used_at"] is not None:
            return None
        row["used_at"] = datetime.now(UTC)
        return dict(row)

    async def set_refresh(self, grant_id: str, refresh_hash: str) -> None:
        self.grants[grant_id]["refresh_hash"] = refresh_hash

    def _full(self, g: dict[str, Any]) -> dict[str, Any]:
        u = self.users.get(g["user_id"], {})
        return {**g, "client_name": self.clients.get(g["client_id"], {}).get("client_name", ""),
                "role": u.get("role"), "full_name": u.get("full_name"), "user_status": u.get("status"),
                "user_organization_id": u.get("organization_id")}

    async def grant_by_refresh(self, refresh_hash: str) -> dict[str, Any] | None:
        found = next((g for g in self.grants.values() if g["refresh_hash"] == refresh_hash), None)
        return self._full(found) if found else None

    async def grant(self, grant_id: str) -> dict[str, Any] | None:
        g = self.grants.get(grant_id)
        return self._full(g) if g else None

    async def touch(self, grant_id: str) -> None:
        if grant_id in self.grants:
            self.grants[grant_id]["last_used_at"] = datetime.now(UTC)

    async def revoke(self, grant_id: str, user_id: str | None = None) -> bool:
        g = self.grants.get(grant_id)
        if g is None or g["revoked_at"] is not None or (user_id is not None and g["user_id"] != user_id):
            return False
        g["revoked_at"], g["refresh_hash"] = datetime.now(UTC), None
        return True

    async def grants_of(self, user_id: str) -> list[dict[str, Any]]:
        return [self._full(g) for g in self.grants.values() if g["user_id"] == user_id and g["revoked_at"] is None]
