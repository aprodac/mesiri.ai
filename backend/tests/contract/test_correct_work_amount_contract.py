# ruff: noqa: F811 -- pytest fixtures imported from the equipment contract test are used as test arguments
"""MOB-35: the amount a work entry was saved with is put right through the entry's own PATCH, with the old value kept
(real Postgres, run with `pytest -m integration`)."""

from __future__ import annotations

import uuid

import pytest

from contract.test_equipment_api_contract import _day, client, test_engine, world  # noqa: F401 -- fixtures
from contract.test_work_photos_contract import _saves_here  # noqa: F401 -- saving work needs the test's own database

pytestmark = pytest.mark.integration


async def test_the_amount_is_put_right_and_the_old_one_kept(client, world):
    w, arun = world, world["arun"]["h"]
    body = {"activity_date": _day(0), "project_id": str(w["villa"]), "site_id": str(w["block_a"]), "work_type": "Plastering",
            "quantities": [{"quantity": "180", "unit": "sqm", "work_type": "Plastering"}]}
    r = await client.post("/progress/activities", headers=arun, json=body)
    assert r.status_code in (200, 201), r.text
    entry = r.json().get("activity_id") or r.json()["id"]
    url = f"/progress/activities/{entry}"
    before = (await client.get(url, headers=arun)).json()["quantities"]
    assert [q["quantity"] for q in before] == ["180.000"]

    r = await client.patch(url, headers=arun, json={"quantity": "150", "narrative": "Hall only"})
    assert r.status_code == 200, r.text
    (now,) = r.json()["quantities"]
    assert (now["quantity"], now["unit"], now["id"]) == ("150.000", before[0]["unit"], before[0]["id"])
    assert r.json()["narrative"] == "Hall only"
    kept = (await client.get(f"{url}/corrections", headers=arun)).json()["items"]
    assert "activity_quantity.quantity" in {c["field_name"] for c in kept}

    # Not zero, not a unit alone, not another entry's amount, not from another project.
    assert (await client.patch(url, headers=arun, json={"quantity": "0"})).status_code == 422
    assert (await client.patch(url, headers=arun, json={"unit_id": before[0]["unit_id"]})).status_code == 422
    r = await client.patch(url, headers=arun, json={"quantity": "5", "quantity_id": str(uuid.uuid4())})
    assert r.status_code == 422
    assert (await client.patch(url, headers=w["ravi"]["h"], json={"quantity": "5"})).status_code == 403
    assert [q["quantity"] for q in (await client.get(url, headers=arun)).json()["quantities"]] == ["150.000"]
