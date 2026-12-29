"""MOB-12: a POST that is safe to send twice.

``@once("place_order")`` under a route's decorator gives it an optional ``Idempotency-Key`` header. The first send
with a key is saved as always and its answer kept; the same person sending the same key again (a retry on a bad
signal, a reply that never arrived) gets that answer back with 200, and nothing is saved again. A refusal keeps
nothing, so the corrected entry can use the same key. Without the header the route is exactly as before.

The key is claimed in the route's own transaction (``conn``), in the table the other saves use
(``idempotency_keys``): a second send that arrives while the first is still running waits for it, and if the first
fails its claim goes with it."""

from __future__ import annotations

import functools
import inspect
import json
from collections.abc import Awaitable, Callable
from typing import Any, get_type_hints

from fastapi import Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from mesiri.domains.shared.execution import idempotency_uuid

STILL_SAVING = "This is already being saved."
OTHER_USE = "This Idempotency-Key was used for something else."


def once(command: str) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[Any]]]:
    """For a route with ``conn`` and ``auth`` (or ``auth_context``) from the usual dependencies."""

    def wrap(route: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        async def send(*args: Any, idempotency_key: Any = None, **given: Any) -> Any:
            # Called from Python, not over HTTP (another route, a test): there is no header.
            if not isinstance(idempotency_key, str) or not idempotency_key.strip():
                return await route(*args, **given)
            conn, auth = given["conn"], given.get("auth") or given["auth_context"]
            key = idempotency_uuid(auth.organization_id, f"{auth.user_id}:{idempotency_key.strip()}")
            claimed = (await conn.execute(text(
                "INSERT INTO idempotency_keys (key, command_type, status) VALUES (:key, :type, 'in_progress') "
                "ON CONFLICT (key) DO NOTHING RETURNING key"), {"key": key, "type": command})).first()
            if claimed is None:
                return await _earlier(conn, key, command)
            answer = await route(*args, **given)
            if isinstance(answer, Response):
                if answer.status_code >= 300:  # refused without raising: nothing saved, nothing kept
                    await conn.execute(text("DELETE FROM idempotency_keys WHERE key = :key"), {"key": key})
                    return answer
                kept = json.loads(bytes(answer.body))
            else:
                kept = jsonable_encoder(answer)
            await conn.execute(text(
                "UPDATE idempotency_keys SET status = 'completed', result = CAST(:result AS jsonb), "
                "completed_at = now() WHERE key = :key"), {"key": key, "result": json.dumps({"answer": kept})})
            return answer

        functools.update_wrapper(send, route)
        # FastAPI reads the signature: the route's own (its string annotations resolved in its module), plus the header.
        del send.__wrapped__  # type: ignore[attr-defined]
        hints = get_type_hints(route, include_extras=True)
        own = inspect.signature(route)
        header = inspect.Parameter("idempotency_key", inspect.Parameter.KEYWORD_ONLY, annotation=str | None,
                                   default=Header(default=None, alias="Idempotency-Key", max_length=200))
        send.__signature__ = own.replace(  # type: ignore[attr-defined]
            parameters=[*(p.replace(annotation=hints.get(p.name, p.annotation)) for p in own.parameters.values()), header],
            return_annotation=hints.get("return", own.return_annotation))
        send.__annotations__ = {**hints, "idempotency_key": str | None}
        return send

    return wrap


async def _earlier(conn: Any, key: str, command: str) -> JSONResponse:
    row = (await conn.execute(text("SELECT command_type, status, result FROM idempotency_keys WHERE key = :key"),
                              {"key": key})).mappings().first()
    if row is not None and row["command_type"] != command:
        raise HTTPException(status_code=422, detail=OTHER_USE)
    if row is None or row["status"] != "completed":
        raise HTTPException(status_code=409, detail=STILL_SAVING)
    result = row["result"]
    result = json.loads(result) if isinstance(result, str) else result
    return JSONResponse(status_code=200, content=result["answer"])
