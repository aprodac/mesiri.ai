# ruff: noqa: F811 -- pytest fixtures imported from other contract tests are used as test arguments
"""WA-317, on a real Postgres: site photos saved with work, and added to work already saved."""

from __future__ import annotations

import base64
import uuid

import pytest

from contract.test_money_and_photo_guards_contract import _received
from contract.test_rates_api_contract import _exec, client, world  # noqa: F401
from contract.test_supplier_ledger_contract import test_engine  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _saves_here(client, test_engine, monkeypatch):
    """The work save opens its own transaction on the app's database: point it at the real one, and leave nothing."""
    from mesiri.bootstrap.settings import Settings
    from mesiri.infrastructure.postgres.database import PostgresDatabase

    database = PostgresDatabase(Settings().postgres)
    await database.connect()
    monkeypatch.setattr("mesiri.domains.shared.execution.database_for", lambda request: database)
    yield
    await database.disconnect()
    for table in ("progress_attachments", "activity_quantities", "activities", "inbound_messages", "outbox_events",
                  "idempotency_keys"):
        await _exec(test_engine, f"DELETE FROM {table}")  # noqa: S608


def _work(w, **more) -> dict:
    return {"project_id": str(w["villa"]), "site_id": str(w["block_a"]), "activity_date": "2026-12-29",
            "work_type": "Plastering", "narrative": "Plastering done", **more}


async def test_photos_are_saved_with_the_work_once_and_shown_in_the_gallery(client, world, test_engine):
    w = world
    keys = [f"media/{uuid.uuid4()}/{i}" for i in range(3)]
    for k in keys:
        await _received(test_engine, w["org"], k)
    h = {**w["admin"]["h"], "Idempotency-Key": "one-save"}
    first = await client.post("/progress/activities", headers=h, json=_work(w, media_object_keys=keys[:2]))
    assert first.status_code == 201, first.text
    again = await client.post("/progress/activities", headers=h, json=_work(w, media_object_keys=keys[:2]))
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]

    url = f"/progress/activities/{first.json()['id']}/photos"
    added = await client.post(url, headers=w["admin"]["h"], json={"media_object_keys": [keys[1], keys[2], keys[2]]})
    assert (added.status_code, added.json()) == (201, {"id": first.json()["id"], "added": 1, "total": 3})
    shown = (await client.get("/progress/gallery", headers=w["admin"]["h"])).json()
    assert shown["total"] == 3 and {i["media_object_key"] for i in shown["items"]} == set(keys)


async def test_another_companys_photo_saves_nothing(client, world, test_engine):
    w = world
    other, theirs = uuid.uuid4(), f"media/{uuid.uuid4()}/a"
    await _exec(test_engine, "INSERT INTO organizations (id, name, deployment_type, db_route, status, created_at, "
                "updated_at) VALUES (:id, 'Other', 'SaaS', 'default', 'active', now(), now())", id=other)
    await _received(test_engine, other, theirs)
    h = w["admin"]["h"]
    for key in (theirs, "media/made-up"):
        got = await client.post("/progress/activities", headers=h, json=_work(w, media_object_keys=[key]))
        assert got.status_code == 404
    assert (await client.get("/progress/activities", headers=h)).json()["total"] == 0

    mine = (await client.post("/progress/activities", headers=h, json=_work(w))).json()["id"]
    assert (await client.post(f"/progress/activities/{mine}/photos", headers=h,
                              json={"media_object_keys": [theirs]})).status_code == 404
    assert (await client.get("/progress/gallery", headers=h)).json()["total"] == 0


async def test_only_work_you_can_reach(client, world, test_engine):
    w = world
    key = f"media/{uuid.uuid4()}/a"
    await _received(test_engine, w["org"], key)
    h = w["admin"]["h"]
    mine = (await client.post("/progress/activities", headers=h, json=_work(w))).json()["id"]
    assert (await client.post(f"/progress/activities/{uuid.uuid4()}/photos", headers=h,
                              json={"media_object_keys": [key]})).status_code == 404
    assert (await client.post(f"/progress/activities/{mine}/photos", headers=h,
                              json={"media_object_keys": []})).status_code == 422
    # Someone of the company who is not on this project.
    for table in ("site_members", "project_members"):
        await _exec(test_engine, f"DELETE FROM {table} WHERE user_id = :u", u=w["arun"]["id"])  # noqa: S608
    assert (await client.post(f"/progress/activities/{mine}/photos", headers=w["arun"]["h"],
                              json={"media_object_keys": [key]})).status_code == 403


JPEG = {"content_type": "image/jpeg", "data_base64": base64.b64encode(b"\xff\xd8\xff" + b"0" * 40).decode()}


async def test_a_photo_from_the_phone_goes_on_the_work_once(client, world, test_engine):
    """MOB-17: the file itself, no WhatsApp message behind it."""
    w = world
    h = w["admin"]["h"]
    mine = (await client.post("/progress/activities", headers=h, json=_work(w))).json()["id"]
    url = f"/progress/activities/{mine}/photos/file"
    first = await client.post(url, headers={**h, "Idempotency-Key": "p-1"}, json={"photo": JPEG})
    assert (first.status_code, first.json()) == (201, {"id": mine, "added": 1, "total": 1}), first.text
    again = await client.post(url, headers={**h, "Idempotency-Key": "p-1"}, json={"photo": JPEG})
    assert again.json() == {"id": mine, "added": 0, "total": 1}
    second = await client.post(url, headers={**h, "Idempotency-Key": "p-2"}, json={"photo": JPEG})
    assert second.json()["total"] == 2
    shown = (await client.get("/progress/gallery", headers=h)).json()
    prefix = f"org/{w['org']}/work/{mine}/"
    assert shown["total"] == 2 and all(i["media_object_key"].startswith(prefix) for i in shown["items"])


async def test_only_a_photo_and_only_on_work_you_can_reach(client, world, test_engine):
    w = world
    h = w["admin"]["h"]
    mine = (await client.post("/progress/activities", headers=h, json=_work(w))).json()["id"]
    url = f"/progress/activities/{mine}/photos/file"
    pdf = {"content_type": "application/pdf", "data_base64": base64.b64encode(b"%PDF-1.4 x").decode()}
    fake = {"content_type": "image/jpeg", "data_base64": base64.b64encode(b"<script>").decode()}
    big = {"content_type": "image/jpeg", "data_base64": base64.b64encode(b"\xff\xd8\xff" + b"0" * 800_000).decode()}
    for wrong in (pdf, fake, big):
        assert (await client.post(url, headers=h, json={"photo": wrong})).status_code == 422
    assert (await client.post(f"/progress/activities/{uuid.uuid4()}/photos/file", headers=h,
                              json={"photo": JPEG})).status_code == 404
    for table in ("site_members", "project_members"):
        await _exec(test_engine, f"DELETE FROM {table} WHERE user_id = :u", u=w["arun"]["id"])  # noqa: S608
    assert (await client.post(url, headers=w["arun"]["h"], json={"photo": JPEG})).status_code == 403
    assert (await client.get("/progress/gallery", headers=h)).json()["total"] == 0
