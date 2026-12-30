"""WA-292 (live, 13 Nov, Mesiri Test Builders): "Site B il 15 bag cement vannu, steel um vannu": the cement came on the
card, the steel was neither prepared nor asked. WA-284 asks "how much?" only for a line the model prepares; one it never
prepares was lost without a word. The code now sees a listed material the message names and the turn left out."""

from __future__ import annotations

import pytest
from tests.agent_api import replaykit as rk
from tests.agent_api.test_api_change_ready_205 import _Turns
from tests.agent_api.test_api_held_280 import AGG20, BAGS, CEMENT, FACTS, PLACES, Api, receipt

from agent_api.agent import GAP_QUANTITY, ApiAgent, named_and_lost
from mesiri_ai.fakes import FakeToolCallingProvider

CEMENT_15 = receipt(CEMENT, "cement", "15 bags cement, Annex", quantity=15, unit=BAGS)
AGGREGATE = receipt(AGG20, "aggregate 20mm", "aggregate 20mm, Annex", quantity=1)
ROWS = [{"id": "1", "name": "Cement"}, {"id": "2", "name": "TMT Steel 12mm", "aliases": ["kambi"]},
        {"id": "3", "name": "TMT Steel 16mm"}, {"id": "4", "name": "Solid Block"}]


async def _run(text: str, *scripts: list):  # noqa: ANN202
    model = _Turns(*(FakeToolCallingProvider(s) for s in scripts))
    turn = await ApiAgent(model, rk._real_tools()).run(  # type: ignore[arg-type]
        Api(catalogue=rk.facts_catalogue(FACTS)), text, facts=FACTS, places=PLACES, language="manglish")
    return turn, model


async def test_a_material_left_out_is_prepared_on_the_second_try_and_its_amount_asked() -> None:
    turn, model = await _run("Annex il 15 bag cement vannu, aggregate um vannu",
                             [[CEMENT_15], "Ready."], [[AGGREGATE], "Sheri."])
    assert model.calls == 2 and "also names aggregate" in model.last_messages[-1].text
    assert [e.body["quantity"] for e in turn.pending] == [15]  # the cement stays; the 1 nobody said is not on the card
    assert [h["gap"] for h in turn.held] == [GAP_QUANTITY] and "ethra?" in turn.question


@pytest.mark.parametrize(("text", "reply"), [
    ("Annex il 15 bag cement vannu", "Ready."),
    ("Annex il 15 bag cement vannu, aggregate um vannu", "Cement ready. Aggregate ethra vannu?"),  # it asked
])
async def test_guard_nothing_left_out_is_one_turn(text: str, reply: str) -> None:
    turn, model = await _run(text, [[CEMENT_15], reply])
    assert model.calls == 1 and len(turn.pending) == 1


def test_which_words_are_a_lost_material() -> None:
    assert named_and_lost("15 bag cement vannu, steel um vannu", ROWS, "15 bags cement") == ["steel"]
    assert named_and_lost("cement vannu, steelum kambiyum vannu", ROWS, "cement") == ["steel"]
    assert named_and_lost("cementum steelum vannu", ROWS, "15 bags cement, TMT Steel 12mm") == []
    assert named_and_lost("15 bag cement at Block A", ROWS, "cement Block A") == []  # a place, not solid blocks
    assert named_and_lost("5 mason, 2 bar", ROWS, "") == []
