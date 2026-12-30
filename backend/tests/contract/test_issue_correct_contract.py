# ruff: noqa: F811 -- pytest fixtures imported from the equipment contract test are used as test arguments
"""WEB-98: an open issue reported wrongly is corrected; a closed one, and another project's, is not (real Postgres,
run with `pytest -m integration`)."""

from __future__ import annotations

import pytest

from contract.test_equipment_api_contract import client, test_engine, world  # noqa: F401 -- fixtures

pytestmark = pytest.mark.integration


async def test_correcting_an_issue(client, world):
    w, arun = world, world["arun"]["h"]
    r = await client.post("/progress/issues", headers=arun, json={
        "project_id": str(w["villa"]), "site_id": str(w["block_a"]), "issue_type": "OTHER", "severity": "LOW",
        "narrative": "Mixr stoped", "delay_duration_minutes": 30})
    assert r.status_code == 201, r.text
    url = f"/progress/issues/{r.json()['id']}"

    r = await client.patch(url, headers=arun, json={"issue_type": "EQUIPMENT_BREAKDOWN", "narrative": " Mixer stopped "})
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["issue_type"], got["severity"], got["narrative"], got["delay_duration_minutes"], got["status"]) == (
        "EQUIPMENT_BREAKDOWN", "LOW", "Mixer stopped", 30, "OPEN")  # only what was sent changed

    assert (await client.patch(url, headers=arun, json={"severity": "AWFUL"})).status_code == 400
    assert (await client.patch(url, headers=arun, json={"severity": None})).status_code == 422
    assert (await client.patch(url, headers=w["ravi"]["h"], json={"severity": "HIGH"})).status_code == 403

    assert (await client.post(f"{url}/resolve", headers=arun, json={"resolution_notes": "Fixed"})).status_code == 200
    assert (await client.patch(url, headers=arun, json={"severity": "HIGH"})).status_code == 409
    assert (await client.get(url, headers=arun)).json()["severity"] == "LOW"
