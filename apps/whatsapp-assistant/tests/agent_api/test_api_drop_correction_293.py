"""WA-293 (live, 13 Nov, Test Builders): "Cement · 20 bags" was waiting, "athu 25 aakku" (make that 25) came, and the
model dropped the entry: the cement was gone. A drop whose message gives a number the entry does not have is said back
to the model once as a correction; a real cancel still goes through."""

from __future__ import annotations

import pytest
from tests.agent_api.standin import stand_in_api
from tests.agent_api.test_api_agent_119 import _two_waiting
from tests.agent_api.test_api_change_ready_205 import _run, _Turns

from agent_api.agent import CHANGE_READY, DROP_READY, PendingWrite, new_figure
from mesiri_ai.fakes import FakeToolCallingProvider

DROP = (DROP_READY, {"numbers": [1]})
CHANGE = (CHANGE_READY, {"number": 1, "changes": [{"field": "quantity", "value": "25"}], "confirm_line": "25 bags cement"})


@pytest.mark.parametrize("text", ["athu 25 aakku", "athu irupathanchu aakku", "make that 25"])
async def test_a_correction_sent_as_a_drop_changes_the_entry_instead(text: str) -> None:
    app = stand_in_api([])
    ready = (await _two_waiting(app))[:1]
    turn = await _run(_Turns(FakeToolCallingProvider([[DROP], "Removed."]),
                             FakeToolCallingProvider([[CHANGE], "Changed to 25."])), ready, app, text)
    assert [(e.summary, e.body["quantity"]) for e in turn.pending] == [("25 bags cement", 25)]
    assert turn.reply == "Changed to 25."


async def test_the_entry_stays_when_the_second_try_does_nothing() -> None:
    app = stand_in_api([])
    ready = (await _two_waiting(app))[:1]
    turn = await _run(_Turns(FakeToolCallingProvider([[DROP], "Removed."]), FakeToolCallingProvider(["Ok."])), ready, app,
                      "athu 25 aakku")
    assert [e.summary for e in turn.pending] == [ready[0].summary]


@pytest.mark.parametrize("text", ["venda", "cancel the 50 bags cement", "2 venda", "remove the cement"])
async def test_guard_a_cancel_removes_it_with_no_second_try(text: str) -> None:
    app = stand_in_api([])
    ready = await _two_waiting(app)
    turn = await _run(FakeToolCallingProvider([[DROP], "Removed."]), ready, app, text)
    assert [c["tool"] for c in turn.calls] == [DROP_READY] and len(turn.pending) == 1


async def test_guard_a_real_cancel_with_another_number_still_goes_through() -> None:
    app = stand_in_api([])
    ready = await _two_waiting(app)
    turn = await _run(FakeToolCallingProvider([[DROP], "Removed."]), ready, app, "cancel it, 30 is for tomorrow")
    assert [e.summary for e in turn.pending] == [ready[1].summary]


def test_a_number_inside_an_id_is_not_the_entrys_own() -> None:
    entry = PendingWrite(tool="record_receipt", method="POST", path="/materials/receipts", summary="20 bags cement", params={},
                         body={"quantity": 20, "site_id": "0431ae5c-25ed-4ffa-8a25-ef1736f1af80"}, idempotency_key="k")
    assert new_figure("athu 25 aakku", [entry], 1) == "25" and new_figure("cancel the 20 bags", [entry], 1) == ""
