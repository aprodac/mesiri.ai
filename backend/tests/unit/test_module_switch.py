"""Unit tests for the per-company module switch (V1 tracker BE-06).

Two halves: the `enabled_modules` setting in the settings catalogue
(domains/organizations/settings.py), and the router gate that enforces it
(domains/shared/modules.py). The gate's most important property is what it
does NOT do: it never turns a request it can't attribute to a company into an
error, so adding it to a router can't break a route that worked before.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import jwt
import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from mesiri.domains.identity.auth_service import ALGORITHM, SECRET_KEY
from mesiri.domains.organizations import router as org_router
from mesiri.domains.organizations import settings
from mesiri.domains.shared import modules
from mesiri.domains.shared.auth import get_current_user

# --- the setting -------------------------------------------------------------


def test_default_is_v1():
    """A company whose modules were never set gets what V1 sells (flipped
    from "everything on" together with WEB-02 and WA-07). Finance is part of
    it since 5 Nov 2026 (Ilan); automations is switched on per company from
    the control panel."""
    assert settings.default_for(settings.ENABLED_MODULES) == list(settings.V1_MODULES)
    assert settings.module_enabled("finance", None)
    assert not settings.module_enabled("automations", None)


def test_v1_modules_are_known_and_include_dpr():
    assert set(settings.V1_MODULES) <= set(settings.MODULES)
    assert "dpr" in settings.V1_MODULES
    # 20 Nov 2026: Accounts is part of V1, on for every company (migration 0563).
    assert "accounts" in settings.V1_MODULES
    assert "ai_apps" in settings.V1_MODULES  # 29 Nov 2026: on for everyone (migration 0569)


def test_validate_canonicalises_order_case_and_duplicates():
    result = settings.validate(settings.ENABLED_MODULES, ["Materials", "labour", "labour"])
    assert result == ["dpr", "labour", "materials"]


def test_validate_always_keeps_dpr():
    assert settings.validate(settings.ENABLED_MODULES, []) == ["dpr"]


def test_validate_rejects_unknown_module():
    with pytest.raises(ValueError, match="unknown module"):
        settings.validate(settings.ENABLED_MODULES, ["dpr", "payroll"])


def test_validate_rejects_non_list():
    with pytest.raises(ValueError):
        settings.validate(settings.ENABLED_MODULES, "dpr")


@pytest.mark.parametrize(
    ("module", "stored", "expected"),
    [
        ("finance", ["dpr", "labour"], False),
        ("labour", ["dpr", "labour"], True),
        ("dpr", [], True),  # always on, even if a stored row omits it
        ("finance", "garbage", True),  # malformed row falls back to the V1 default (finance in it)
        ("automations", "garbage", False),
        ("labour", "garbage", True),
        ("finance", None, True),
        ("automations", None, False),
        ("finance", ["dpr", "finance"], True),
    ],
)
def test_module_enabled(module, stored, expected):
    assert settings.module_enabled(module, stored) is expected


def test_enabled_modules_is_superadmin_only():
    assert settings.ENABLED_MODULES in settings.SUPERADMIN_ONLY_KEYS


# --- the gate ----------------------------------------------------------------

ORG = uuid.uuid4()


def _token(org: str) -> str:
    return "Bearer " + jwt.encode(
        {"sub": str(uuid.uuid4()), "org": org, "role": "ADMIN"}, SECRET_KEY, algorithm=ALGORITHM
    )


class _FakeDatabase:
    """Mimics PostgresDatabase.transaction(), including its habit of mapping
    ANY exception raised while it is open to a 500-class error -- the trap
    the gate's first version fell into."""

    class MappedError(Exception):
        pass

    @asynccontextmanager
    async def transaction(self):
        try:
            yield object()
        except Exception as exc:
            raise self.MappedError("postgres unavailable") from exc


@pytest.fixture
def client(monkeypatch):
    """A gated app: `/thing` has no auth of its own, `/secured` requires a
    token like real routes do. The settings read is faked."""
    stored: dict[uuid.UUID, object] = {}

    class FakeRepo:
        def __init__(self, conn):
            pass

        async def get(self, organization_id, key):
            assert key == settings.ENABLED_MODULES
            return stored.get(organization_id, settings.default_for(key))

    monkeypatch.setattr(modules, "PostgresOrganizationSettingsRepository", FakeRepo)

    router = APIRouter(dependencies=[Depends(modules.require_module("finance"))])

    @router.get("/thing")
    async def thing() -> dict:
        return {"ok": True}

    @router.get("/secured")
    async def secured(user: dict = Depends(get_current_user)) -> dict:
        return {"ok": True}

    app = FastAPI()
    app.include_router(router)
    app.state.container = SimpleNamespace(material_db=_FakeDatabase())
    test_client = TestClient(app, raise_server_exceptions=False)
    test_client.stored = stored  # type: ignore[attr-defined]
    return test_client


def test_route_auth_errors_are_not_turned_into_500s(client):
    """Regression (production, 2026-10-13): the gate held the request's DB
    transaction open around the route, so the route's own 401 was mapped to
    a 500. The gate's read must be closed before the route runs."""
    assert client.get("/secured").status_code == 401


def test_gate_passes_when_module_is_on(client):
    client.stored[ORG] = ["dpr", "finance"]
    assert client.get("/thing", headers={"Authorization": _token(str(ORG))}).status_code == 200


def test_gate_lets_finance_through_for_a_company_on_the_default(client):
    """No stored row = the V1 default, which has finance since 5 Nov 2026 (Ilan)."""
    response = client.get("/thing", headers={"Authorization": _token(str(ORG))})
    assert response.status_code == 200


def test_gate_blocks_when_module_is_off(client):
    client.stored[ORG] = ["dpr", "labour"]
    response = client.get("/thing", headers={"Authorization": _token(str(ORG))})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "MODULE_DISABLED"
    assert response.json()["detail"]["module"] == "finance"


def test_gate_never_rejects_a_request_without_a_company(client):
    """No token, a bad token, or a platform admin (empty org): the gate steps
    aside and leaves auth to the route, exactly as before it existed."""
    client.stored[ORG] = ["dpr"]
    assert client.get("/thing").status_code == 200
    assert client.get("/thing", headers={"Authorization": "Bearer nonsense"}).status_code == 200
    assert client.get("/thing", headers={"Authorization": _token("")}).status_code == 200


def test_unknown_module_name_fails_at_declaration():
    with pytest.raises(ValueError, match="unknown module"):
        modules.require_module("payroll")


# --- the customer settings endpoint -------------------------------------------


async def test_company_admin_cannot_change_modules():
    body = org_router.OrganizationSettingUpdate(key=settings.ENABLED_MODULES, value=["dpr"])
    with pytest.raises(HTTPException) as exc:
        await org_router.update_company_setting(
            body, admin={"org": str(ORG), "sub": str(uuid.uuid4())}, conn=None
        )
    assert exc.value.status_code == 403


# --- the control panel catalogue (SA-07) ---------------------------------------


def test_module_catalogue_matches_modules_and_flags():
    catalogue = settings.module_catalogue()
    assert [m["key"] for m in catalogue] == list(settings.MODULES)
    by_key = {m["key"]: m for m in catalogue}
    assert by_key["dpr"]["always_on"] is True
    assert by_key["finance"]["always_on"] is False
    assert by_key["labour"]["in_v1"] is True
    assert by_key["finance"]["in_v1"] is True
    assert by_key["automations"]["in_v1"] is False
    assert all(m["label"] and m["description"] for m in catalogue)
