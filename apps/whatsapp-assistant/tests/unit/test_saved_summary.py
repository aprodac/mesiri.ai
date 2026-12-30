"""Request 57, A2/B3: replies say what was saved, from the saved data."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from interactions.response_handler import render_execution_reply
from interactions.saved_summary import render_saved, summarise_draft
from mesiri_contracts.application.results.execution_result import ExecutionResult, ExecutionStatus
from mesiri_contracts.assistant.draft_action import DraftActionType
from mesiri_contracts.assistant.v2.draft_action import DraftActionV2
from runtime.reply_language import localize_saved_lines


def _draft(action: DraftActionType, fields: dict) -> DraftActionV2:
    return DraftActionV2(
        draft_id="draft_1",
        correlation_id="cor_1",
        workflow_instance_id="wf_1",
        action_type=action,
        organization_id="11111111-1111-4111-8111-111111111111",
        user_id="22222222-2222-4222-8222-222222222222",
        fields=fields,
    )


@pytest.mark.parametrize(
    ("action", "fields", "expected"),
    [
        (
            DraftActionType.RECORD_LABOUR_ATTENDANCE,
            {"lines": [{"trade": "mason", "headcount": 6}, {"trade": "helper", "headcount": 10}]},
            "16 workers (6 mason, 10 helper)",
        ),
        (  # MOB-23: someone marked absent is told, never counted
            DraftActionType.RECORD_LABOUR_ATTENDANCE,
            {"lines": [{"worker_name": "Ravi", "trade": "mason", "headcount": 1},
                       {"worker_name": "Anu", "trade": "helper", "headcount": 1, "attendance_status": "absent"}]},
            "1 worker (1 mason), 1 absent",
        ),
        (
            DraftActionType.RECORD_LABOUR_ATTENDANCE,
            {"lines": [{"worker_name": "Ravi", "trade": "mason", "headcount": 1}]},
            "1 worker (1 mason)",
        ),
        (
            DraftActionType.CREATE_ACTIVITY,
            {"work_type": "plastering", "location": "2nd floor", "progress_percent": 40,
             "narrative": "Plastering 2nd floor 40% aayi"},
            "Plastering, 2nd floor: 40%",
        ),
        (
            DraftActionType.CREATE_ACTIVITY,
            {"work_type": "plastering", "quantities": [{"quantity": 180, "unit": "sqm"}]},
            "Plastering: 180 sqm",
        ),
        (
            DraftActionType.RECORD_MATERIAL_RECEIPT,
            {"material_name": "cement", "quantity": 25, "unit": "bags"},
            "Cement in: 25 bags",
        ),
        (
            DraftActionType.RECORD_MATERIAL_USAGE,
            {"material_name": "cement", "quantity": "5.0", "unit": "bags"},
            "Cement used: 5 bags",
        ),
        (
            DraftActionType.RECORD_MATERIAL_RECEIPT,
            {"material_name": "cement", "quantity": 100, "unit": "bags", "supplier": "Sharma Traders"},
            "Cement in: 100 bags (Sharma Traders)",
        ),
        (
            DraftActionType.RECORD_MATERIAL_USAGE,
            {"material_name": "cement", "quantity": 20, "unit": "bags", "work_item": "slab"},
            "Cement used: 20 bags (slab)",
        ),
        (
            DraftActionType.RECORD_MATERIAL_RECEIPT,
            {"material_name": "sand", "quantity": 1.429, "unit": "cum", "reported_quantity": 40,
             "reported_unit": "bags", "supplier": "Kerala Sands"},
            "Sand in: 1.429 cum (40 bags; Kerala Sands)",
        ),
        (
            DraftActionType.RECORD_EXPENSE,
            {"amount": "4500", "category": "transport"},
            "Expense ₹4500 (Transport)",
        ),
        (
            DraftActionType.RECORD_SITE_ISSUE,
            {"issue_type": "WEATHER", "narrative": "rain stopped work"},
            "Issue (weather): rain stopped work (Medium severity)",
        ),
        (
            DraftActionType.RECORD_SITE_ISSUE,
            {"issue_type": "OTHER", "narrative": "Question for your engineer: Can we pour the slab tomorrow?"},
            "Question for your engineer: Can we pour the slab tomorrow?",
        ),
    ],
)
def test_summary_is_built_from_the_saved_fields_not_the_message(action, fields, expected):
    assert summarise_draft(_draft(action, fields)) == expected


def test_the_senders_raw_words_never_appear():
    summary = summarise_draft(
        _draft(
            DraftActionType.RECORD_LABOUR_ATTENDANCE,
            {"narrative": "6 mason, 10 helper vannu",
             "lines": [{"trade": "mason", "headcount": 6}, {"trade": "helper", "headcount": 10}]},
        )
    )
    assert "vannu" not in summary


def test_render_saved_one_line_or_bullets():
    assert render_saved(["12 workers"]) == "✅ Saved: 12 workers"
    assert render_saved(["12 workers", "Cement in: 25 bags"]) == (
        "✅ Saved:\n• 12 workers\n• Cement in: 25 bags"
    )
    assert render_saved([]) == ""


def test_execution_reply_says_what_was_saved_else_the_generic_thanks():
    ok = ExecutionResult(status=ExecutionStatus.SUCCEEDED, idempotency_key="k", material_row_id="r")
    draft = _draft(DraftActionType.RECORD_MATERIAL_RECEIPT, {"material_name": "cement", "quantity": 25, "unit": "bags"})
    assert render_execution_reply(ok, draft) == "✅ Saved: Cement in: 25 bags"
    assert render_execution_reply(ok) == "✅ Recorded. Thank you."
    unknown = _draft(DraftActionType.CREATE_PROJECT, {"name": "X"})
    assert render_execution_reply(ok, unknown) == "✅ Recorded. Thank you."


def test_label_words_follow_the_senders_language_but_numbers_and_trades_do_not():
    text = "✅ Saved:\n• 16 workers (6 mason, 10 helper)\n• Cement in: 25 bags\n\nWrong? Reply UNDO."
    ml = localize_saved_lines(text, "Malayalam", "native")
    assert "• 16 തൊഴിലാളികൾ (6 mason, 10 helper)" in ml
    assert "• Cement വന്നു: 25 bags" in ml
    assert ml.endswith("Wrong? Reply UNDO.")
    # English letters (Manglish) and English stay as written.
    assert localize_saved_lines(text, "Malayalam", "latin") == text
    assert localize_saved_lines(text, None, "native") == text


# -- request 104, D1: the line shows what the DPR will carry -----------------------


def _issue(**fields):  # noqa: ANN003, ANN202
    from datetime import date

    from interactions.saved_summary import summarise_draft

    draft = SimpleNamespace(
        action_type=DraftActionType.RECORD_SITE_ISSUE,
        fields={"issue_type": "WEATHER", "narrative": "Heavy rain, work stopped", **fields},
    )
    return summarise_draft(draft, today=date(2026, 10, 24))


def test_an_issue_of_yesterday_shows_the_day_the_hours_and_the_severity():
    line = _issue(occurred_date="2026-10-23", delay_duration_minutes=180, severity="HIGH")
    assert line == "Issue (weather): Heavy rain, work stopped (yesterday, 23 Oct · 3 h lost · High severity)"


def test_an_issue_of_today_leaves_the_day_out():
    line = _issue(occurred_date="2026-10-24", delay_duration_minutes=90, severity="MEDIUM")
    assert line.endswith("(1.5 h lost · Medium severity)")


def test_an_older_day_is_just_the_date_and_a_short_delay_is_minutes():
    line = _issue(occurred_date="2026-10-20", delay_duration_minutes=45, severity="LOW")
    assert line.endswith("(20 Oct · 45 min lost · Low severity)")
