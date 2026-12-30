"""WA-288 (live, 13 Nov, Test Builders): "1 Numbers Steel-il ethra Kilograms undu?" answered "2 ton" was prepared as
"1 Numbers Steel = 2 Kilograms". The unit said with the answer is read by the code: a standard measure is converted, a
unit it cannot place is never taken as the one asked."""

from __future__ import annotations

import uuid

import pytest
from fastapi import Depends, HTTPException
from tests.agent_api.test_api_size_direction_232 import _save, _say
from tests.agent_api.test_api_size_requests_168 import ADMIN, ENGINEER
from tests.agent_api.test_api_stock_unit_165 import (
    KG,
    NOS,
    UNITS,
    Harness,
    Store,
    _receipt,
    _tools,  # noqa: F401 -- the autouse fixture
)

from mesiri.domains.shared.auth import get_current_user
from mesiri_ai.fakes import FakeToolCallingProvider

TON = str(uuid.uuid4())
UNITS[TON] = ("tons", "Tons")
STEEL = str(uuid.uuid4())


class SteelStore(Store):
    """Steel counted in kg; the API converts tons to kg and nothing else, as the real one's unit facts do."""

    def __init__(self) -> None:
        super().__init__()
        self.catalog.append({"id": STEEL, "name": "Steel", "aliases": ["steel"], "default_unit_id": KG})

    def api(self):
        app = super().api()
        plain = next(r for r in app.router.routes if getattr(r, "path", "") == "/materials/{material_id}/unit-check")
        app.router.routes.remove(plain)

        @app.get("/materials/{material_id}/unit-check")
        async def unit_check(material_id: str, unit_id: str, one_unit_equals: float | None = None,
                             size_unit_id: str | None = None, jwt: dict = Depends(get_current_user)):
            answer = await plain.endpoint(material_id=material_id, unit_id=unit_id, jwt=jwt)
            if one_unit_equals is not None and size_unit_id:
                if size_unit_id != TON:
                    raise HTTPException(status_code=422, detail="cannot be turned into Kilograms by a standard measure")
                answer |= {"one_unit_equals_in_stock": f"{one_unit_equals * 1000:g}", "size_unit_name": "Tons"}
            return answer

        return app


async def _asked(ctx=ADMIN) -> tuple[SteelStore, Harness]:
    store = SteelStore()
    h = Harness(store, FakeToolCallingProvider(["-"]))
    await h.hold(language="manglish")
    await _say(h, "3 steel vannu", [[_receipt(STEEL, "steel", NOS, 3, "3 steel Tower A")], "Ok."], ctx)
    assert (await h.state())["size_needed"][0]["small"] == "Kilograms"
    return store, h


@pytest.mark.parametrize("reply", ["2 ton", "2 tonne", "1 steel 2 ton undu", "2 ടൺ"])
async def test_two_ton_is_two_thousand_kilos(reply: str) -> None:
    store, h = await _asked()
    await _say(h, reply, ["Ready."])
    lines = [p["summary"] for p in (await h.state())["pending"]]
    assert any("= 2 Tons (= 2000 Kilograms)" in x for x in lines) and any("(= 6000 Kilograms)" in x for x in lines), lines
    await _save(h)
    assert store.one_unit[(STEEL, NOS)] == 2000 and store.received == [("Steel", 6000.0)]


async def test_an_engineers_size_in_tons_reaches_the_admin_in_kilos() -> None:
    store, h = await _asked(ENGINEER)
    await _say(h, "2 ton", ["Ready."], ENGINEER)
    line = next(p for p in (await h.state())["pending"] if p["tool"] == "record_receipt")
    assert (line["body"]["unit_id"], line["body"]["quantity"]) == (KG, 6000)
    assert float(store.size_requests[-1]["proposed_one_unit_equals"]) == 2000


@pytest.mark.parametrize("reply", ["2 quintal", "2 bags", "2 load"])
async def test_a_unit_that_cannot_be_converted_is_never_taken_as_kilos(reply: str) -> None:
    store, h = await _asked()
    await _say(h, reply, ["Kilograms-il parayamo?"])
    state = await h.state()
    assert [p["tool"] for p in state["pending"]] == ["record_receipt"] and state["size_needed"]
    assert (STEEL, NOS) not in store.one_unit


@pytest.mark.parametrize("reply", ["12", "12 kg", "12 kilo undu", "12 undakum", "1 steel 12 kg"])
async def test_guard_the_unit_asked_or_none_is_taken_as_before(reply: str) -> None:
    store, h = await _asked()
    await _say(h, reply, ["Ready."])
    await _save(h)
    assert store.one_unit[(STEEL, NOS)] == 12 and store.received == [("Steel", 36.0)]
