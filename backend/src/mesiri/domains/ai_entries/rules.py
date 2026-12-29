"""AIC-06: who checks an entry sent from an AI app, and what each state means. Pure.

One rule for the panel, the bell and the connector:

- A person who may check that kind of entry themselves (a project manager's delivery, finance's payment) saves at once:
  there is nobody above to ask. Everyone else's waits (``hold``) or counts and is checked after (``count``).
- Nobody checks their own entry. A reviewer sees entries of the projects and sites they can reach; one with no
  project (a new material) needs someone who reaches every project.
"""

from __future__ import annotations

from typing import Any

from mesiri.authorization.context import AuthorizationContext
from mesiri.authorization.roles import (
    may_act_on_material_requests,
    may_manage_money,
    may_view_expenses,
)

#: In the records, or not, by state. ``saving``: being written now.
PENDING, SAVING, UNCHECKED, ACCEPTED, SAVED, SENT_BACK, WITHDRAWN, REFUSED = (
    "pending", "saving", "unchecked", "accepted", "saved", "sent_back", "withdrawn", "refused")
WAITING = (PENDING, UNCHECKED)

SITE, EXPENSE, MONEY = "site", "expense", "money"
_MONEY_TOOLS = frozenset({
    "pay_expense", "pay_supplier", "pay_wages", "approve_wage_sheet", "give_labour_advance", "record_client_receipt",
    "give_subcontract_advance", "approve_subcontract_bill", "undo_expense"})
_EXPENSE_TOOLS = frozenset({
    "record_expense", "add_expense_category", "link_bill_deliveries", "record_subcontract_bill",
    "reject_subcontract_bill"})

#: Writes that are not an entry waiting for a check: the person's own preferences, a request or stock count that the
#: office already decides on its own page, and reports being sent (the API limits who may send to others).
NOT_REVIEWED = frozenset({
    "set_reply_language", "set_start_mode", "ask_for_material", "change_material_request", "cancel_material_request",
    "start_stock_count", "count_stock", "send_dpr", "send_report_to", "schedule_report"})


#: Office decisions, never an entry for the office to approve: a site role is told so at once instead of being queued.
OFFICE_ONLY = frozenset({
    "decide_material_request", "approve_wage_sheet", "pay_wages", "approve_subcontract_bill", "reject_subcontract_bill",
    "pay_expense", "pay_supplier", "record_client_receipt", "give_subcontract_advance", "award_quotes",
    "create_project", "update_project", "add_project_member", "add_person"})


def office_only(role: str | None, tool: str) -> bool:
    """True when ``tool`` is an office decision and ``role`` is not an office role."""
    return tool in OFFICE_ONLY and not may_view_expenses(role)


def review_group(tool: str) -> str:
    if tool in _MONEY_TOOLS:
        return MONEY
    return EXPENSE if tool in _EXPENSE_TOOLS else SITE


def may_review(role: str | None, group: str) -> bool:
    if group == MONEY:
        return may_manage_money(role)
    if group == EXPENSE:
        return may_view_expenses(role)
    return may_act_on_material_requests(role)  # the people who run the projects


def groups_for(role: str | None) -> list[str]:
    return [g for g in (SITE, EXPENSE, MONEY) if may_review(role, g)]


def in_scope(auth: AuthorizationContext, project_id: Any, site_id: Any) -> bool:
    if auth.project_scope.grants_all_org_projects:
        return True
    if project_id is None or project_id not in auth.project_scope.project_ids:
        return False
    sites = auth.site_scope_for_project(project_id)
    if sites.grants_all_sites:
        return True
    return site_id is not None and site_id in sites.site_ids


def summary(lines: list[dict[str, Any]]) -> str:
    """The entry in a few words, for a row: "Cement · 50 bags · Malabar Traders", "Mason 6 · Helper 4"."""
    return " · ".join(f"{ln['label']} {ln['value']}" if ln.get("row") else str(ln["value"]) for ln in lines[:3])


def can_decide(auth: AuthorizationContext, entry: dict[str, Any]) -> bool:
    return (entry["user_id"] != auth.user_id and may_review(auth.role, entry["review_group"])
            and in_scope(auth, entry["project_id"], entry["site_id"]))
