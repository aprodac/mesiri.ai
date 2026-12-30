"""REST API for client billing (NXT-01, NXT-02).

  GET   /billing/clients                       the company's clients, each with its projects and contract value
  POST  /billing/clients                       add a client
  PATCH /billing/clients/{client_id}           change a client's details
  GET   /projects/{project_id}/contract        the project's client and contract terms (null when not set)
  PUT   /projects/{project_id}/contract        set them: an existing client_id, or a new client by name

  GET   /billing/ra-bills?project_id=          RA bills, newest first per project
  POST  /projects/{project_id}/ra-bills        a new draft from the measured work not billed yet
  GET   /billing/ra-bills/{bill_id}            one bill with its lines and money
  PATCH /billing/ra-bills/{bill_id}            a draft's date, period and notes
  PUT   /billing/ra-bills/{bill_id}/lines/{line_id}   a draft line's quantity (the suggested one is kept)
  POST  /billing/ra-bills/{bill_id}/submit     freeze it: the money is stored, it is sent to the client
  POST  /billing/ra-bills/{bill_id}/certify    what the client's engineer certified (may differ), and when
  POST  /billing/ra-bills/{bill_id}/cancel     a submitted bill withdrawn (its quantities go back to "not billed")
  DELETE /billing/ra-bills/{bill_id}           remove a draft
  GET   /billing/receivables?project_id=       NXT-03: what each client owes, by age, with its open bills
  GET   /billing/retention?project_id=         UXA-12: retention each client holds, per project, and when it is due
  PUT   /projects/{project_id}/defects-end     the day the contract's defects period ends (when retention is due)
  GET   /billing/receipts?project_id=          money received from clients, newest first
  POST  /billing/receipts                      record money received: against a bill, on account, an advance, or retention
  POST  /billing/receipts/{receipt_id}/cancel  take a receipt back (kept, marked cancelled)

  GET   /projects/{project_id}/payment-stages  FB-01: the client's payment schedule, each stage reached or not, and
                                               what should have come in against what did
  POST  /projects/{project_id}/payment-stages  add a stage (name, amount, the schedule activity that reaches it)
  PATCH /billing/payment-stages/{stage_id}     change a stage, or mark one tied to no activity reached (reached_on)
  DELETE /billing/payment-stages/{stage_id}    remove a stage that is on no bill
  GET   /billing/payment-alerts?project_id=    every project behind on payment: the stage reached, the money short

Who: the owner, an admin and finance (``may_manage_money``), within the projects they can reach: the plan's default
for decision D-N3 (docs/plans/next-modules-plan.md), the narrowest existing money rule, until Ilan decides otherwise.
"""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.authorization.context import AuthorizationContext
from mesiri.authorization.roles import may_manage_money
from mesiri.domains.billing import contracts
from mesiri.domains.projects.router import get_auth_context
from mesiri.domains.shared.modules import require_module
from mesiri.domains.shared.once import once
from mesiri.infrastructure.postgres.dependency import get_db_conn

router = APIRouter(tags=["billing"], dependencies=[Depends(require_module("dpr"))])

_Pct = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
_Money = Field(default=None, ge=0, max_digits=16, decimal_places=2)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


class ClientIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=200)
    gstin: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=1000)

    active: bool = Field(default=True, description="WEB-97: false: switched off, kept but not offered for a new contract")

    _clean_text = field_validator("name", "contact_person", "phone", "email", "gstin", "address", "notes")(_clean)

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.upper().replace(" ", "")
        if len(v) != 15 or not v.isalnum():
            raise ValueError("a GSTIN is 15 letters and digits (e.g. 32ABCDE1234F1Z5)")
        return v


class ContractIn(BaseModel):
    client_id: uuid.UUID | None = None
    new_client: ClientIn | None = Field(default=None, description="A client not saved yet (name at least)")
    contract_no: str | None = Field(default=None, max_length=80)
    contract_value: Decimal | None = _Money
    signed_on: datetime.date | None = None
    retention_pct: Decimal | None = _Pct
    mobilisation_advance: Decimal | None = _Money
    advance_recovery_pct: Decimal | None = _Pct
    gst_pct: Decimal | None = _Pct
    tds_pct: Decimal | None = _Pct
    defect_liability_months: int | None = Field(default=None, ge=0, le=120)
    payment_terms: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=1000)
    contract_type: Literal["measured", "lump_sum"] = Field(
        default="measured", description="FB-01: measured (bills from the BOQ's measured work) or lump_sum (bills "
                                        "from the payment stages reached)")

    defects_end_on: datetime.date | None = Field(
        default=None, description="UXA-12: when the defects period ends and the retention is due. Left out: kept")

    _clean_text = field_validator("contract_no", "payment_terms", "notes")(_clean)


def _require(auth: AuthorizationContext, project_id: uuid.UUID | None = None) -> None:
    if not may_manage_money(auth.role):
        raise HTTPException(status_code=403, detail="Only the owner, an admin or finance can see client contracts "
                                                    "and bills")
    if project_id is not None and not auth.project_scope.grants_all_org_projects \
            and project_id not in auth.project_scope.project_ids:
        raise HTTPException(status_code=403, detail="Not authorized for this project")


def _out(value: Any) -> Any:
    """Dates as ISO strings, ids as strings, money as exact strings ("756000.00"), never floats."""
    if isinstance(value, datetime.date | datetime.datetime):
        return value.isoformat()
    if isinstance(value, uuid.UUID | Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _out(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_out(v) for v in value]
    return value


async def _project_name(conn: AsyncConnection, org: uuid.UUID, project_id: uuid.UUID) -> str:
    from sqlalchemy import text

    name = (await conn.execute(text("SELECT name FROM projects WHERE id = :p AND organization_id = :org"),
                               {"p": project_id, "org": org})).scalar()
    if name is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return name


async def _new_client(conn: AsyncConnection, auth: AuthorizationContext, body: ClientIn) -> Any:
    if not body.name:
        raise HTTPException(status_code=422, detail="A client needs a name")
    if same := await contracts.client_named(conn, auth.organization_id, body.name):
        saved = await contracts.get_client(conn, auth.organization_id, same)
        what = "pick them" if saved["active"] else "they are switched off, switch them back on in Clients"
        raise HTTPException(status_code=409, detail=f"A client called '{body.name}' is already saved: {what}")
    return await contracts.create_client(conn, auth.organization_id, body.model_dump(exclude_unset=True), auth.user_id)


@router.get("/billing/clients")
async def list_clients(auth: AuthorizationContext = Depends(get_auth_context),
                       conn: AsyncConnection = Depends(get_db_conn)):
    _require(auth)
    clients = await contracts.list_clients(conn, auth.organization_id)
    if not auth.project_scope.grants_all_org_projects:
        allowed = auth.project_scope.project_ids
        for c in clients:
            c["projects"] = [p for p in c["projects"] if p["id"] in allowed]
    return _out(clients)


@router.post("/billing/clients", status_code=201)
async def create_client(body: ClientIn, auth: AuthorizationContext = Depends(get_auth_context),
                        conn: AsyncConnection = Depends(get_db_conn)):
    _require(auth)
    client_id = await _new_client(conn, auth, body)
    return _out(await contracts.get_client(conn, auth.organization_id, client_id))


@router.patch("/billing/clients/{client_id}")
async def update_client(client_id: uuid.UUID, body: ClientIn, auth: AuthorizationContext = Depends(get_auth_context),
                        conn: AsyncConnection = Depends(get_db_conn)):
    _require(auth)
    if await contracts.get_client(conn, auth.organization_id, client_id) is None:
        raise HTTPException(status_code=404, detail="Client not found")
    values = body.model_dump(exclude_unset=True)
    if "name" in values:
        if not values["name"]:
            raise HTTPException(status_code=422, detail="A client needs a name")
        if await contracts.client_named(conn, auth.organization_id, values["name"], exclude=client_id):
            raise HTTPException(status_code=409, detail=f"Another client is already called '{values['name']}'")
    await contracts.update_client(conn, auth.organization_id, client_id, values)
    return _out(await contracts.get_client(conn, auth.organization_id, client_id))


@router.get("/projects/{project_id}/contract")
async def get_contract(project_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                       conn: AsyncConnection = Depends(get_db_conn)):
    _require(auth, project_id)
    name = await _project_name(conn, auth.organization_id, project_id)
    contract = await contracts.get_contract(conn, auth.organization_id, project_id)
    return _out({"project": {"id": project_id, "name": name}, "contract": contract})


@router.put("/projects/{project_id}/contract")
async def put_contract(project_id: uuid.UUID, body: ContractIn,
                       auth: AuthorizationContext = Depends(get_auth_context),
                       conn: AsyncConnection = Depends(get_db_conn)):
    """Set the project's client and contract terms. Every term is written: one left out becomes empty, except
    ``defects_end_on``, which is also set on its own (``/defects-end``) and is kept."""
    _require(auth, project_id)
    org = auth.organization_id
    name = await _project_name(conn, org, project_id)
    if body.client_id and body.new_client:
        raise HTTPException(status_code=422, detail="Pick a saved client or add a new one, not both")
    if body.mobilisation_advance and body.contract_value and body.mobilisation_advance > body.contract_value:
        raise HTTPException(status_code=422, detail="The advance is more than the contract value")
    before = await contracts.get_contract(conn, org, project_id)
    client_id = body.client_id
    if client_id is not None and await contracts.get_client(conn, org, client_id) is None:
        raise HTTPException(status_code=422, detail="That client is not in your client list")
    if body.new_client is not None:
        client_id = await _new_client(conn, auth, body.new_client)
    terms = body.model_dump(exclude={"client_id", "new_client"})
    if "defects_end_on" not in body.model_fields_set:
        terms["defects_end_on"] = (before or {}).get("defects_end_on")
    await contracts.put_contract(conn, org, project_id, client_id, terms, auth.user_id)
    after = await contracts.get_contract(conn, org, project_id)
    if after and after["client_name"]:
        await contracts.name_project_client(conn, org, project_id, after["client_name"],
                                            before["client_name"] if before else None)
    return _out({"project": {"id": project_id, "name": name}, "contract": after})


class DefectsEndIn(BaseModel):
    defects_end_on: datetime.date | None = Field(description="Empty clears it")


@router.put("/projects/{project_id}/defects-end")
async def set_defects_end(project_id: uuid.UUID, body: DefectsEndIn,
                          auth: AuthorizationContext = Depends(get_auth_context),
                          conn: AsyncConnection = Depends(get_db_conn)):
    """UXA-12: the day the contract's defects period ends, alone. Answers the project's retention, when it has any."""
    from mesiri.domains.billing import retention

    _require(auth, project_id)
    org = auth.organization_id
    await _project_name(conn, org, project_id)
    await retention.set_due(conn, org, project_id, body.defects_end_on, auth.user_id)
    rows = await retention.held(conn, org, {project_id}, await _today(conn, org))
    return _out({"defects_end_on": body.defects_end_on, "retention": rows[0] if rows else None})


# -- RA bills (NXT-02) ---------------------------------------------------------------------------------------------

class BillCreate(BaseModel):
    bill_date: datetime.date | None = None
    period_to: datetime.date | None = None


class BillUpdate(BaseModel):
    bill_date: datetime.date | None = None
    period_to: datetime.date | None = None
    notes: str | None = Field(default=None, max_length=1000)

    _clean_text = field_validator("notes")(_clean)


class LineQuantity(BaseModel):
    quantity: Decimal = Field(ge=0, max_digits=14, decimal_places=3)


class Certify(BaseModel):
    certified_amount: Decimal = Field(ge=0, max_digits=16, decimal_places=2)
    certified_on: datetime.date | None = None


async def _bill(conn: AsyncConnection, auth: AuthorizationContext, bill_id: uuid.UUID) -> dict[str, Any]:
    from mesiri.domains.billing import bills

    _require(auth)
    bill = await bills.get(conn, auth.organization_id, bill_id)
    if bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")
    _require(auth, bill["project_id"])
    return bill


def _draft(bill: dict[str, Any]) -> None:
    if bill["status"] != "draft":
        raise HTTPException(status_code=409, detail=f"{bill['ref']} is {bill['status']}; only a draft can change")


async def _today(conn: AsyncConnection, org: uuid.UUID) -> datetime.date:
    from mesiri.application.dpr.project_day import company_today

    return await company_today(conn, org)


@router.get("/billing/ra-bills")
async def list_ra_bills(project_id: uuid.UUID | None = None, auth: AuthorizationContext = Depends(get_auth_context),
                        conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import bills

    _require(auth, project_id)
    scope = None if auth.project_scope.grants_all_org_projects else set(auth.project_scope.project_ids)
    if project_id is not None:
        scope = {project_id}
    return _out(await bills.list_bills(conn, auth.organization_id, scope))


@router.post("/projects/{project_id}/ra-bills", status_code=201)
async def create_ra_bill(project_id: uuid.UUID, body: BillCreate,
                         auth: AuthorizationContext = Depends(get_auth_context),
                         conn: AsyncConnection = Depends(get_db_conn)):
    from sqlalchemy import text

    from mesiri.domains.billing import bills

    _require(auth, project_id)
    org = auth.organization_id
    await _project_name(conn, org, project_id)
    # The deductions come from the contract: without terms a bill would go out with no GST, retention or TDS.
    if not (await conn.execute(text("SELECT 1 FROM project_contracts WHERE organization_id = :org AND project_id = :p"),
                               {"org": org, "p": project_id})).scalar():
        raise HTTPException(status_code=422, detail="Set the client and the contract terms first (retention, advance, "
                                                    "GST, TDS; 0 where none): every bill works them out from these.")
    draft = (await conn.execute(text(
        "SELECT number FROM ra_bills WHERE organization_id = :org AND project_id = :p AND status = 'draft'"),
        {"org": org, "p": project_id})).scalar()
    if draft is not None:
        raise HTTPException(status_code=409, detail=f"{bills.ref(draft)} is still a draft: submit or remove it first")
    today = await _today(conn, org)
    bill_id, added = await bills.create_draft(conn, org, project_id, body.bill_date or today,
                                              body.period_to or today, auth.user_id)
    if added == 0:
        from mesiri.domains.billing import stages

        if await stages.contract_type(conn, org, project_id) == "lump_sum":
            raise HTTPException(status_code=422, detail="No payment stage to bill: a lump-sum contract is billed by "
                                                        "stage, and every stage reached is already on a bill (or "
                                                        "none is reached yet)")
        raise HTTPException(status_code=422, detail="No measured work to bill: every priced BOQ line's measured "
                                                    "quantity is already on a bill (or no line has a client rate)")
    return _out(await bills.get(conn, org, bill_id))


@router.get("/billing/ra-bills/{bill_id}")
async def get_ra_bill(bill_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                      conn: AsyncConnection = Depends(get_db_conn)):
    return _out(await _bill(conn, auth, bill_id))


@router.patch("/billing/ra-bills/{bill_id}")
async def update_ra_bill(bill_id: uuid.UUID, body: BillUpdate, auth: AuthorizationContext = Depends(get_auth_context),
                         conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import bills

    bill = await _bill(conn, auth, bill_id)
    _draft(bill)
    values = body.model_dump(exclude_unset=True)
    if "bill_date" in values and values["bill_date"] is None:
        raise HTTPException(status_code=422, detail="A bill needs a date")
    await bills.update_details(conn, bill_id, values)
    return _out(await bills.get(conn, auth.organization_id, bill_id))


@router.put("/billing/ra-bills/{bill_id}/lines/{line_id}")
async def set_ra_bill_line(bill_id: uuid.UUID, line_id: uuid.UUID, body: LineQuantity,
                           auth: AuthorizationContext = Depends(get_auth_context),
                           conn: AsyncConnection = Depends(get_db_conn)):
    """The office's quantity for one line of a draft (D-N1: measured by default, editable before submitting; the
    suggested quantity stays on the line, so the change shows)."""
    from mesiri.domains.billing import bills

    bill = await _bill(conn, auth, bill_id)
    _draft(bill)
    if not await bills.set_quantity(conn, bill_id, line_id, body.quantity):
        raise HTTPException(status_code=404, detail="Line not found on this bill")
    return _out(await bills.get(conn, auth.organization_id, bill_id))


@router.post("/billing/ra-bills/{bill_id}/submit")
async def submit_ra_bill(bill_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                         conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import bills

    bill = await _bill(conn, auth, bill_id)
    _draft(bill)
    if not any(Decimal(ln["quantity"]) > 0 for ln in bill["lines"]):
        raise HTTPException(status_code=422, detail="Every line is 0: nothing to bill")
    await bills.submit(conn, bill, auth.user_id)
    return _out(await bills.get(conn, auth.organization_id, bill_id))


@router.post("/billing/ra-bills/{bill_id}/certify")
async def certify_ra_bill(bill_id: uuid.UUID, body: Certify, auth: AuthorizationContext = Depends(get_auth_context),
                          conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import bills

    bill = await _bill(conn, auth, bill_id)
    if bill["status"] not in ("submitted", "certified"):
        raise HTTPException(status_code=409, detail="Only a submitted bill can be certified")
    await bills.set_status(conn, bill_id, "certified", certified_amount=body.certified_amount,
                           certified_on=body.certified_on or await _today(conn, auth.organization_id))
    return _out(await bills.get(conn, auth.organization_id, bill_id))


@router.post("/billing/ra-bills/{bill_id}/cancel")
async def cancel_ra_bill(bill_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                         conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import bills

    bill = await _bill(conn, auth, bill_id)
    if bill["status"] != "submitted":
        raise HTTPException(status_code=409, detail="Only a submitted bill can be withdrawn (a draft is removed, a "
                                                    "certified one stays)")
    await bills.set_status(conn, bill_id, "cancelled")
    return _out(await bills.get(conn, auth.organization_id, bill_id))


@router.delete("/billing/ra-bills/{bill_id}", status_code=204)
async def delete_ra_bill(bill_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                         conn: AsyncConnection = Depends(get_db_conn)):
    from fastapi import Response

    from mesiri.domains.billing import bills

    bill = await _bill(conn, auth, bill_id)
    _draft(bill)
    await bills.delete_draft(conn, bill_id)
    return Response(status_code=204)



# -- NXT-03: money received from clients, and what they owe ---------------------------------------------------------


class ReceiptIn(BaseModel):
    project_id: uuid.UUID | None = Field(default=None, description="Needed when no ra_bill_id is given")
    ra_bill_id: uuid.UUID | None = Field(default=None, description="The RA bill it pays; none: on account, advance or retention")
    kind: str = Field(default="bill", description="bill (against ra_bill_id), on_account, advance (mobilisation), or "
                                                    "retention (released by the client)")
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    received_on: datetime.date | None = None
    account_id: uuid.UUID = Field(description="The company account it came into (money_accounts)")
    method: str | None = Field(default=None, max_length=40)
    reference: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=500)

    _clean_text = field_validator("method", "reference", "notes")(_clean)


def _scope_ids(auth: AuthorizationContext, project_id: uuid.UUID | None) -> set | None:
    if project_id is not None:
        return {project_id}
    return None if auth.project_scope.grants_all_org_projects else set(auth.project_scope.project_ids)


@router.get("/billing/to-bill")
async def work_to_bill(project_id: uuid.UUID | None = None, auth: AuthorizationContext = Depends(get_auth_context),
                       conn: AsyncConnection = Depends(get_db_conn)):
    """WEB-91: measured work that is on no client bill yet, at the client rate, per project (most first) and in
    total: what a new RA bill would start from (``bills.unbilled_lines``, the same working). Before retention,
    advance recovery and GST. Read-only; the same people as the bills themselves.

    ``drafts`` / ``draft_amount`` (UXA-11): work on a draft bill, not in ``amount`` (it is on a bill) but not asked for
    either. ``last_billed_on``: per project with either, its latest bill sent."""

    from mesiri.domains.billing import bills, ra

    _require(auth, project_id)
    scope = _scope_ids(auth, project_id)
    rows = await bills.billable_projects(conn, auth.organization_id)
    projects = []
    for p in rows:
        if scope is not None and p.id not in scope:
            continue
        lines = await bills.unbilled_lines(conn, auth.organization_id, p.id)
        amount = sum((ra.line_amount(ln["quantity"], ln["line"]["client_rate"]) for ln in lines), Decimal(0))
        if amount > 0:
            projects.append({"project_id": p.id, "project": p.name, "lines": len(lines), "amount": amount,
                             # FB-01: a lump-sum project's lines are payment stages reached, not BOQ work.
                             "stages": lines[0]["line"].get("payment_stage_id") is not None})
    projects.sort(key=lambda x: -x["amount"])
    drafts = await bills.drafts(conn, auth.organization_id, scope)
    sent = await bills.last_sent(conn, auth.organization_id)
    for row in (*projects, *drafts):
        row["last_billed_on"] = sent.get(row["project_id"])
    return _out({"amount": ra.money(sum((x["amount"] for x in projects), Decimal(0))), "projects": projects,
                 "draft_amount": ra.money(sum((x["amount"] for x in drafts), Decimal(0))), "drafts": drafts})


@router.get("/billing/receivables")
async def receivables(project_id: uuid.UUID | None = None, auth: AuthorizationContext = Depends(get_auth_context),
                      conn: AsyncConnection = Depends(get_db_conn)):
    """Per client, most owed first: outstanding (each bill sent, its net less the money received on it and the
    on-account money applied oldest first), the age buckets, the open bills, money received not applied yet, and
    mobilisation advances received (recovered through the bills, never applied). ``domains/billing/receivables.py``."""
    from mesiri.domains.billing import receipts

    _require(auth, project_id)
    today = await _today(conn, auth.organization_id)
    data = await receipts.owed(conn, auth.organization_id, _scope_ids(auth, project_id), today)
    total = sum((c["outstanding"] for c in data["clients"]), Decimal(0))
    buckets = {k: sum((c["buckets"][k] for c in data["clients"]), Decimal(0)) for k in ("0_30", "31_60", "61_90", "90_plus")}
    return _out({"date": today, "outstanding": total, "buckets": buckets,
                 "clients": [{**c, "open_bills": [{k: b[k] for k in ("id", "ref", "project_id", "project", "bill_date",
                                                                      "due", "received", "left", "days", "bucket")}
                                                  for b in c["open_bills"]]} for c in data["clients"]]})


@router.get("/billing/retention")
async def client_retention(project_id: uuid.UUID | None = None, auth: AuthorizationContext = Depends(get_auth_context),
                           conn: AsyncConnection = Depends(get_db_conn)):
    """UXA-12: retention clients hold, per project, what is due first (``domains/billing/retention.py``): held on the
    bills sent, received, left, due_on (or expected_on, an estimate) and state. ``totals``: left, and due now."""
    from mesiri.domains.billing import retention

    _require(auth, project_id)
    today = await _today(conn, auth.organization_id)
    rows = await retention.held(conn, auth.organization_id, _scope_ids(auth, project_id), today)
    totals = {"left": sum((r["left"] for r in rows), Decimal(0)),
              "due": sum((r["left"] for r in rows if r["state"] == "due"), Decimal(0)),
              "no_date": sum(1 for r in rows if r["state"] == "no_date")}
    return _out({"date": today, "totals": totals, "projects": rows})


@router.get("/billing/receipts")
async def list_client_receipts(project_id: uuid.UUID | None = None,
                               auth: AuthorizationContext = Depends(get_auth_context),
                               conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import receipts

    _require(auth, project_id)
    return _out({"receipts": await receipts.list_receipts(conn, auth.organization_id, _scope_ids(auth, project_id))})


@router.post("/billing/receipts", status_code=201)
@once("record_client_receipt")
async def record_client_receipt(body: ReceiptIn, auth: AuthorizationContext = Depends(get_auth_context),
                                conn: AsyncConnection = Depends(get_db_conn)):
    """Money a client paid. Against a bill (``ra_bill_id``): the bill must be sent (submitted or certified) and not
    paid beyond what it has left (the rest is on account: say so, record it as such). On account / advance: the
    project's. Retention: the project's, never more than the client still holds. The account must be the company's. Answers the receipt and what the bill or project has left."""
    from mesiri.domains.billing import contracts, receipts, retention

    _require(auth)
    org = auth.organization_id
    if body.kind not in ("bill", "on_account", "advance", "retention"):
        raise HTTPException(status_code=422, detail="kind is bill, on_account, advance or retention")
    today = await _today(conn, org)
    bill = None
    if body.kind == "bill":
        if body.ra_bill_id is None:
            raise HTTPException(status_code=422, detail="Say which RA bill it pays (ra_bill_id), or record it on account")
        bill = await _bill(conn, auth, body.ra_bill_id)
        if bill["status"] not in ("submitted", "certified"):
            raise HTTPException(status_code=409, detail=f"{bill['ref']} is {bill['status']}: only a bill sent to the "
                                                        "client can be paid")
        project_id = bill["project_id"]
        settled = await receipts.owed(conn, org, {project_id}, today)
        left = next((b["left"] for b in settled["bills"] if b["id"] == bill["id"]), Decimal(0))
        if body.amount > left:
            raise HTTPException(status_code=422, detail=(
                f"{bill['ref']} has ₹{left:,.2f} left; record ₹{left:,.2f} against it and the rest on account."))
    else:
        if body.ra_bill_id is not None:
            raise HTTPException(status_code=422, detail="Money on account, an advance or retention is not for one bill")
        if body.project_id is None:
            raise HTTPException(status_code=422, detail="Say which project it is for (project_id)")
        project_id = body.project_id
        _require(auth, project_id)
        if body.kind == "retention":
            rows = await retention.held(conn, org, {project_id}, today)
            left = rows[0]["left"] if rows else Decimal(0)
            if body.amount > left:
                raise HTTPException(status_code=422, detail=(
                    f"The client holds ₹{left:,.2f} retention on this project; record the rest on account."))
    account = (await conn.execute(text("SELECT id FROM money_accounts WHERE id = :a AND organization_id = :org "
                                       "AND status = 'active'"), {"a": body.account_id, "org": org})).scalar()
    if account is None:
        raise HTTPException(status_code=422, detail="That account is not one of the company's active accounts")
    contract = await contracts.get_contract(conn, org, project_id)
    client_id = (bill or {}).get("client_id") or (contract or {}).get("client_id")
    receipt_id = await receipts.record(conn, org, {
        "project_id": project_id, "client_id": client_id, "ra_bill_id": body.ra_bill_id, "kind": body.kind,
        "amount": body.amount, "received_on": body.received_on or today, "account_id": body.account_id,
        "method": body.method, "reference": body.reference, "notes": body.notes}, auth.user_id)
    if body.kind == "retention":
        rows = await retention.held(conn, org, {project_id}, today)
        return _out({"receipt": await receipts.get_receipt(conn, org, receipt_id), "retention_left": rows[0]["left"]})
    settled = await receipts.owed(conn, org, {project_id}, today)
    left = (next((b["left"] for b in settled["bills"] if b["id"] == body.ra_bill_id), None) if bill
            else sum((b["left"] for b in settled["bills"]), Decimal(0)))
    return _out({"receipt": await receipts.get_receipt(conn, org, receipt_id),
                 "bill_left" if bill else "project_left": left, "bill_ref": bill["ref"] if bill else None})


@router.post("/billing/receipts/{receipt_id}/cancel")
async def cancel_client_receipt(receipt_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                                conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import receipts

    _require(auth)
    receipt = await receipts.get_receipt(conn, auth.organization_id, receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail="Receipt not found")
    _require(auth, receipt["project_id"])
    if receipt["status"] == "cancelled":
        raise HTTPException(status_code=409, detail="Already cancelled")
    await receipts.cancel(conn, receipt_id, auth.user_id)
    return _out(await receipts.get_receipt(conn, auth.organization_id, receipt_id))


# -- Payment stages (FB-01) ----------------------------------------------------------------------------------------

class StageIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    amount: Decimal | None = _Money
    work_package_id: uuid.UUID | None = Field(default=None, description="The schedule activity whose completion "
                                                                        "reaches the stage (usually a milestone)")
    reached_on: datetime.date | None = Field(default=None, description="For a stage tied to no activity: the day "
                                                                       "it was reached (null: not reached)")
    sort_order: int | None = Field(default=None, ge=0, le=10_000)
    notes: str | None = Field(default=None, max_length=1000)

    _clean_text = field_validator("name", "notes")(_clean)


async def _stage(conn: AsyncConnection, auth: AuthorizationContext, stage_id: uuid.UUID) -> dict[str, Any]:
    from mesiri.domains.billing import stages

    _require(auth)
    stage = await stages.get_stage(conn, auth.organization_id, stage_id)
    if stage is None:
        raise HTTPException(status_code=404, detail="Payment stage not found")
    _require(auth, stage["project_id"])
    return stage


async def _check_activity(conn: AsyncConnection, org: uuid.UUID, project_id: Any, activity_id: Any) -> None:
    from mesiri.domains.billing import stages

    if activity_id is not None and not await stages.activity_in_project(conn, org, project_id, activity_id):
        raise HTTPException(status_code=422, detail="That schedule activity is not in this project")


@router.get("/projects/{project_id}/payment-stages")
async def list_payment_stages(project_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                              conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import stages

    _require(auth, project_id)
    name = await _project_name(conn, auth.organization_id, project_id)
    state = await stages.project_state(conn, auth.organization_id, project_id)
    for s in state["stages"]:
        s["bill_ref"] = f"RA-{s['bill_number']:02d}" if s.get("bill_number") else None
    return _out({"project": {"id": project_id, "name": name}, **state})


@router.post("/projects/{project_id}/payment-stages", status_code=201)
async def create_payment_stage(project_id: uuid.UUID, body: StageIn,
                               auth: AuthorizationContext = Depends(get_auth_context),
                               conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import stages

    _require(auth, project_id)
    org = auth.organization_id
    await _project_name(conn, org, project_id)
    if not body.name or body.amount is None:
        raise HTTPException(status_code=422, detail="A stage needs a name and the amount the client pays at it")
    await _check_activity(conn, org, project_id, body.work_package_id)
    values = body.model_dump(exclude_unset=True)
    if body.work_package_id is not None:
        values["reached_on"] = None  # reached when its activity is completed, never by hand as well
    stage_id = await stages.create_stage(conn, org, project_id, values, auth.user_id)
    return _out(await stages.get_stage(conn, org, stage_id))


@router.patch("/billing/payment-stages/{stage_id}")
async def update_payment_stage(stage_id: uuid.UUID, body: StageIn,
                               auth: AuthorizationContext = Depends(get_auth_context),
                               conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import stages

    stage = await _stage(conn, auth, stage_id)
    org = auth.organization_id
    values = body.model_dump(exclude_unset=True)
    if "name" in values and not values["name"]:
        raise HTTPException(status_code=422, detail="A stage needs a name")
    if "amount" in values and values["amount"] is None:
        raise HTTPException(status_code=422, detail="A stage needs an amount (0 if none)")
    if stage["bill_number"] is not None and ("amount" in values or "work_package_id" in values):
        raise HTTPException(status_code=409, detail=f"The stage is on RA-{stage['bill_number']:02d}: cancel that bill "
                                                    "before changing its amount or what reaches it")
    if "work_package_id" in values:
        await _check_activity(conn, org, stage["project_id"], values["work_package_id"])
    activity = values.get("work_package_id", stage["work_package_id"])
    if activity is not None and values.get("reached_on") is not None:
        raise HTTPException(status_code=422, detail="The stage is reached when its schedule activity is completed: "
                                                    "mark the activity done on the schedule")
    if activity is not None:
        values["reached_on"] = None
    await stages.update_stage(conn, org, stage_id, values)
    return _out(await stages.get_stage(conn, org, stage_id))


@router.delete("/billing/payment-stages/{stage_id}", status_code=204)
async def delete_payment_stage(stage_id: uuid.UUID, auth: AuthorizationContext = Depends(get_auth_context),
                               conn: AsyncConnection = Depends(get_db_conn)):
    from mesiri.domains.billing import stages

    stage = await _stage(conn, auth, stage_id)
    if stage["bill_number"] is not None:
        raise HTTPException(status_code=409, detail=f"The stage is on RA-{stage['bill_number']:02d}: cancel that "
                                                    "bill first")
    await stages.delete_stage(conn, auth.organization_id, stage_id)


@router.get("/billing/payment-alerts")
async def payment_alerts(project_id: uuid.UUID | None = None, auth: AuthorizationContext = Depends(get_auth_context),
                         conn: AsyncConnection = Depends(get_db_conn)):
    """FB-01: every project whose client has paid less than the stages reached so far ask for, most short first:
    the follow-up for finance the day a milestone is marked done."""
    from mesiri.domains.billing import stages

    _require(auth, project_id)
    found = await stages.alerts(conn, auth.organization_id, _scope_ids(auth, project_id))
    total = sum((a["short"] for a in found), Decimal(0))
    return _out({"short": total, "projects": found})
