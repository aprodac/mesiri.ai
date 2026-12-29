# ruff: noqa: F811 -- pytest fixtures imported from other contract tests are used as test arguments
"""SEC-02 and SEC-05 (approved by Ilan, 29 Dec 2026), on a real Postgres.

SEC-02: the timeline shows expenses, transfers and wage totals only to a role that may see spending.
SEC-05: a stored photo is attached only by the company whose WhatsApp received it. Without the check, whoever knew
another company's key could attach that photo to their own bill and then open it.
"""

from __future__ import annotations

import json
import uuid

import pytest

from contract.test_partner_contract import _setup
from contract.test_rates_api_contract import _exec, client, world  # noqa: F401
from contract.test_supplier_ledger_contract import test_engine  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
async def _leave_nothing(client, test_engine):
    """What these tests add, removed before ``client`` empties the tables it knows."""
    yield
    for table in ("timeline_entries", "inbound_messages"):
        await _exec(test_engine, f"DELETE FROM {table}")  # noqa: S608


async def _entry(engine, w, event: str, about: str, summary: str, payload: dict) -> None:
    await _exec(engine, "INSERT INTO timeline_entries (id, organization_id, project_id, site_id, event_type, summary, "
                "payload, occurred_at, source_aggregate_type, source_aggregate_id) VALUES (gen_random_uuid(), :org, :p, "
                ":s, :e, :w, CAST(:pl AS jsonb), now(), :a, gen_random_uuid())",
                org=w["org"], p=w["villa"], s=w["block_a"], e=event, w=summary, pl=json.dumps(payload), a=about)


async def test_the_timeline_hides_money_from_a_site_engineer(client, world, test_engine):
    w = world
    await _exec(test_engine, "DELETE FROM timeline_entries WHERE organization_id = :o", o=w["org"])
    await _entry(test_engine, w, "ExpenseRecorded", "expense", "INR 15000 expense recorded", {"amount": "15000"})
    await _entry(test_engine, w, "MoneyTransactionTransferred", "money_transaction",
                 "INR 90000 transferred between accounts", {"amount": "90000"})
    await _entry(test_engine, w, "LabourAttendanceRecorded", "labour_attendance_report", "12 workers recorded",
                 {"total_headcount": 12, "total_cost": "9600"})

    seen = (await client.get("/timeline", headers=w["arun"]["h"])).json()
    assert [x["event_type"] for x in seen["items"]] == ["LabourAttendanceRecorded"] and seen["total"] == 1
    assert seen["items"][0]["payload"] == {"total_headcount": 12}
    asked = (await client.get("/timeline?event_type=ExpenseRecorded", headers=w["arun"]["h"])).json()
    assert asked == {"items": [], "total": 0}
    days = (await client.get("/timeline/day-summary", headers=w["arun"]["h"])).json()["items"]
    assert {d["event_type"] for d in days} == {"LabourAttendanceRecorded"}

    # The owner still sees everything.
    owner = (await client.get("/timeline", headers=w["admin"]["h"])).json()
    assert owner["total"] == 3
    assert {x["payload"].get("amount") or x["payload"].get("total_cost") for x in owner["items"]} == {"15000", "90000", "9600"}
    assert len((await client.get("/timeline/day-summary", headers=w["admin"]["h"])).json()["items"]) == 3


async def _received(engine, org, key: str) -> None:
    await _exec(engine, "INSERT INTO inbound_messages (id, correlation_id, sender_wa_id, message_type, raw_payload, "
                "media_object_key, dedup_key, raw_payload_captured, organization_id) VALUES (gen_random_uuid(), :c, "
                "'919800000000', 'image', '{}'::jsonb, :k, :c, false, :org)", c=uuid.uuid4().hex, k=key, org=org)


async def test_a_photo_of_another_company_is_refused_everywhere_it_can_be_attached(client, world, test_engine):
    w = world
    other = uuid.uuid4()
    await _exec(test_engine, "INSERT INTO organizations (id, name, deployment_type, db_route, status, created_at, "
                "updated_at) VALUES (:id, 'Other', 'SaaS', 'default', 'active', now(), now())", id=other)
    theirs, ours = f"media/{uuid.uuid4()}/a", f"media/{uuid.uuid4()}/b"
    await _received(test_engine, other, theirs)
    await _received(test_engine, w["org"], ours)
    wo, _, ph = await _setup(client, w)
    line = wo["lines"][0]["id"]
    h = w["admin"]["h"]

    async def send(kind: str, key: str):
        if kind == "supplier bill":
            return await client.post("/materials/invoices", headers=h, json={
                "project_id": str(w["villa"]), "site_id": str(w["block_a"]), "supplier_name": "Malabar",
                "media_object_key": key, "invoice_total": "4200",
                "lines": [{"material_id": w["cement"], "unit_id": w["units"]["bags"], "quantity": "10", "unit_cost": "420"}]})
        if kind == "subcontract bill":
            return await client.post(f"/subcontracts/work-orders/{wo['id']}/bills", headers=h, json={
                "lines": [{"line_id": line, "quantity": "1"}], "media_object_key": key})
        if kind == "measurement":
            return await client.post(f"/subcontracts/work-orders/{wo['id']}/measurements", headers=h, json={
                "line_id": line, "quantity": "1", "photo_key": key})
        return await client.post("/partner/bills", headers=ph, json={
            "work_order_id": wo["id"], "lines": [{"line_id": line, "quantity": "1"}], "media_object_key": key})

    got = {}
    for kind in ("supplier bill", "measurement", "subcontract bill", "subcontractor's own bill"):
        got[kind] = [(await send(kind, k)).status_code for k in (theirs, "media/made-up", ours)]
    assert got == dict.fromkeys(got, [404, 404, 201])


async def test_every_route_that_takes_a_stored_photo_is_known_here(client, world):
    """A new route that takes a WhatsApp photo's key must check whose it is (``require_our_photo``), then join this list."""
    spec = client._transport.app.openapi()  # noqa: SLF001
    schemas = spec["components"]["schemas"]
    takes = {
        f"{method.upper()} {path}" for path, ops in spec["paths"].items() for method, op in ops.items()
        for media in op.get("requestBody", {}).get("content", {}).values()
        if {"media_object_key", "media_object_keys", "photo_key"} & set(
            schemas.get(media["schema"].get("$ref", "").rsplit("/", 1)[-1], {}).get("properties", {}))
    }
    assert takes == {
        "POST /expenses", "POST /expenses/{expense_id}/attachments", "POST /materials/invoices",
        "POST /subcontracts/work-orders/{wo_id}/bills", "POST /subcontracts/work-orders/{wo_id}/bills/check",  # saves nothing
        "POST /subcontracts/work-orders/{wo_id}/measurements", "POST /partner/bills",
        "POST /progress/activities", "POST /progress/activities/{activity_id}/photos",  # WA-317
        "POST /tasks", "POST /tasks/{task_id}/status", "POST /tasks/{task_id}/comments",
    }
