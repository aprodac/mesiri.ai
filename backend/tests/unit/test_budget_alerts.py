"""CC-23: what counts as over budget, what a person is told, and the words (domains/costing/alerts.py)."""

from __future__ import annotations

from mesiri.domains.costing.alerts import FAR, HEADING, PAST, crossings, message, to_tell


def _project(budget="1000000.00", forecast="1000000.00", over=()):
    return {"budget": budget, "forecast": forecast, "over": list(over)}


def _line(id="a", planned="1000", rate="100", earned=None, cost=None, work="Plastering"):
    return {"id": id, "work": work, "planned_quantity": planned, "labour_rate": rate, "earned_labour": earned,
            "labour_cost": cost}


def test_a_project_crosses_at_two_percent_ten_percent_and_when_the_money_is_spent():
    assert crossings(_project(forecast="1019000.00"), "500000", []) == []
    assert crossings(_project(forecast="1020000.00"), "500000", [])[0]["level"] == HEADING
    assert crossings(_project(forecast="1100000.00"), "500000", [])[0]["level"] == FAR
    assert crossings(_project(forecast="1100000.00"), "1000001", [])[0]["level"] == PAST


def test_a_project_too_early_to_forecast_is_never_an_alert():
    assert crossings({"budget": "100.00", "forecast": None, "over": []}, "5000000", []) == []


def test_a_line_is_past_its_labour_budget_or_heading_ten_percent_past_it():
    past = _line("a", earned="80000", cost="101000")                     # budget 1,00,000
    heading = _line("b", earned="50000", cost="60000")                   # at this pace 1,20,000
    fine = _line("c", earned="50000", cost="54000")                      # 8% over: not worth a message
    early = _line("d", earned="5000", cost="9000")                       # under 10% earned: too early
    small = _line("e", planned="10", earned="500", cost="900")           # Rs 800 over: too small
    unpriced = _line("f", rate=None, cost="90000")
    got = crossings(_project(), "0", [fine, heading, early, small, unpriced, past])
    assert [(c["key"], c["level"]) for c in got] == [("line:a", PAST), ("line:b", FAR)]
    assert got[1]["over"] == "20000.00" and got[1]["percent_done"] == "50"


def test_a_person_hears_a_crossing_once_and_again_only_when_it_gets_worse():
    now = [{"key": "project", "level": FAR}, {"key": "line:a", "level": PAST}]
    assert to_tell(now, {}) == now
    assert to_tell(now, {"project": FAR, "line:a": PAST}) == []
    assert to_tell(now, {"project": HEADING, "line:a": PAST}) == [now[0]]


def test_the_message_says_how_much_and_on_what():
    over = crossings(_project(forecast="1120000.00", over=["Labour"]), "600000",
                     [_line("a", earned="80000", cost="101000")] + [
                         _line(str(i), earned="50000", cost="60000", work=f"Work {i}") for i in range(5)])
    said = message("Villa Kakkanad", over)
    assert said.startswith("⚠️ *Villa Kakkanad*: over budget\n🔴 The project is heading ₹1,20,000 over (12%): ₹11,20,000")
    assert "Over on: labour." in said
    assert "🔴 Plastering: ₹1,01,000 of labour, budget ₹1,00,000, 80% of the work done." in said
    assert "🟠 Work 0: labour heading ₹20,000 over its ₹1,00,000, 50% of the work done." in said
    assert "and 2 more lines." in said
