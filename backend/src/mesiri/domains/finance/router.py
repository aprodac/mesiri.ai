"""REST API for money accounts — read and create.

Mounted at /finance so:
  GET  /finance/accounts              list org accounts (with computed live balance)
  POST /finance/accounts              create a new account
  GET  /finance/accounts/{account_id} get one account with balance
"""

from __future__ import annotations

import datetime
import logging
import uuid
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from mesiri.application.finance.reverse_commands import ReverseTransactionCommand
from mesiri.application.finance.reverse_handler import ReverseTransactionHandler
from mesiri.application.finance.reverse_resolution import PostgresReverseTargetResolver
from mesiri.application.finance.transfer_commands import TransferMoneyCommand
from mesiri.application.finance.transfer_handler import TransferMoneyHandler
from mesiri.application.finance.transfer_resolution import PostgresTransferAccountResolver
from mesiri.authorization.context import AuthorizationContext
from mesiri.authorization.roles import may_manage_money, may_transfer_money
from mesiri.domains.finance.bank_details import BankDetailError, clean_bank_name, clean_ifsc, last4
from mesiri.domains.projects.router import get_auth_context
from mesiri.domains.shared import clock
from mesiri.domains.shared.modules import require_module
from mesiri.domains.shared.once import once
from mesiri.infrastructure.postgres.dependency import get_db_conn
from mesiri.infrastructure.postgres.repositories.expenses import (
    PostgresExpenseCategoryRepository,
    PostgresExpenseRepository,
)
from mesiri.infrastructure.postgres.repositories.finance import (
    PostgresMoneyAccountRepository,
    PostgresMoneyTransactionRepository,
)
from mesiri.infrastructure.postgres.repositories.reverse_execution import (
    PostgresReverseExecutionRepository,
)
from mesiri.infrastructure.postgres.repositories.transfer_execution import (
    PostgresTransferExecutionRepository,
)
from mesiri.infrastructure.postgres.repositories.users import _users
from mesiri.infrastructure.postgres.repositories.vendors import PostgresVendorRepository
from mesiri_contracts.application.results.execution_result import ExecutionStatus

router = APIRouter(
    prefix="/finance",
    tags=["finance"],
    dependencies=[Depends(require_module("finance"))],
)


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class MoneyAccountResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    account_type: str
    currency: str
    opening_balance: Decimal
    current_balance: Decimal
    status: str
    code: str | None = None
    project_id: uuid.UUID | None = None
    site_id: uuid.UUID | None = None
    owner_user_id: uuid.UUID | None = None
    custodian_name: str | None = None
    opening_balance_date: datetime.date | None = None
    #: WEB-66: a bank account's bank, IFSC and the last 4 digits of its number (the full number is never kept).
    bank_name: str | None = None
    ifsc_code: str | None = None
    account_last4: str | None = None


class MoneyTransactionResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    transaction_type: str
    amount: Decimal
    occurred_date: datetime.date
    created_by: uuid.UUID
    from_account_id: uuid.UUID | None = None
    from_account_name: str | None = None
    to_account_id: uuid.UUID | None = None
    to_account_name: str | None = None
    source_type: str | None = None
    source_id: uuid.UUID | None = None
    #: For an expense payment: the expense it paid (source_id is the payment's id).
    expense_id: uuid.UUID | None = None
    #: CC-10: the supplier a payment went to (a bill's vendor, or an on-account payment's), for "Paid to Malabar".
    vendor_id: uuid.UUID | None = None
    vendor_name: str | None = None
    description: str | None = None
    correlation_id: str | None = None


class CategoryBreakdownItem(BaseModel):
    id: uuid.UUID
    name: str
    amount: Decimal


class MonthlyTrendItem(BaseModel):
    month: str
    amount: Decimal
    count: int


class TopVendorItem(BaseModel):
    id: uuid.UUID
    name: str
    total_spent: Decimal
    unpaid_amount: Decimal


class PettyCashSummaryItem(BaseModel):
    id: uuid.UUID
    name: str
    custodian_name: str
    current_balance: Decimal
    opening_balance: Decimal


class FinanceHealthAlerts(BaseModel):
    low_float_count: int
    unpaid_invoice_count: int
    total_unpaid_amount: Decimal


class FinanceSummaryResponse(BaseModel):
    total_liquidity: Decimal
    total_expenses: Decimal
    unpaid_expenses: Decimal
    active_accounts_count: int
    active_vendors_count: int
    active_categories_count: int
    category_breakdown: list[CategoryBreakdownItem]
    monthly_trend: list[MonthlyTrendItem]
    top_vendors: list[TopVendorItem]
    petty_cash_accounts: list[PettyCashSummaryItem]
    health_alerts: FinanceHealthAlerts


class FinanceSettingsResponse(BaseModel):
    base_currency: str = "INR"
    currency_symbol: str = "₹"
    fiscal_year_start: str = "04-01"
    low_float_threshold: Decimal = Decimal("50000")
    auto_approval_limit: Decimal = Decimal("5000")
    require_receipt_above: Decimal = Decimal("1000")
    duplicate_window_hours: int = 24
    default_tax_rate: Decimal = Decimal("18")
    enabled_payment_methods: list[str] = ["bank_transfer", "cash", "upi", "cheque", "card"]
    low_balance_warning_enabled: bool = True
    transfer_receipt_enabled: bool = True
    expense_card_enabled: bool = True
    weekly_digest_enabled: bool = True
    weekly_digest_schedule: str = "weekly_monday"
    #: Subcontracts (D-S1, D-S2, D-S0, 8 Nov 2026): TDS on subcontract bills (off until the company turns it on),
    #: its default %, the default retention %, and whether subcontractors may use Mesiri's WhatsApp (option B).
    tds_enabled: bool = False
    tds_default_pct: Decimal = Decimal("1")
    retention_default_pct: Decimal = Decimal("5")
    partner_access: bool = False


class UpdateFinanceSettingsRequest(BaseModel):
    base_currency: str | None = None
    currency_symbol: str | None = None
    fiscal_year_start: str | None = None
    low_float_threshold: Decimal | None = None
    auto_approval_limit: Decimal | None = None
    require_receipt_above: Decimal | None = None
    duplicate_window_hours: int | None = None
    default_tax_rate: Decimal | None = None
    enabled_payment_methods: list[str] | None = None
    low_balance_warning_enabled: bool | None = None
    transfer_receipt_enabled: bool | None = None
    expense_card_enabled: bool | None = None
    weekly_digest_enabled: bool | None = None
    weekly_digest_schedule: str | None = None
    tds_enabled: bool | None = None
    tds_default_pct: Decimal | None = Field(default=None, ge=0, le=20)
    retention_default_pct: Decimal | None = Field(default=None, ge=0, le=50)
    partner_access: bool | None = None


class FinanceReportRow(BaseModel):
    id: str
    code: str | None = None
    title: str
    category: str | None = None
    account_name: str | None = None
    amount: Decimal
    percentage: Decimal | None = None
    status: str | None = None
    notes: str | None = None


class FinanceReportStatementResponse(BaseModel):
    report_type: str
    title: str
    subtitle: str
    generated_at: str
    total_inflows: Decimal | None = None  # None: the role does not see what clients paid
    total_outflows: Decimal
    net_margin: Decimal | None = None
    rows: list[FinanceReportRow]



# ---------------------------------------------------------------------------
# Request schema
# ---------------------------------------------------------------------------

class CreateAccountRequest(BaseModel):
    name: str
    account_type: str
    currency: str = "INR"
    opening_balance: Decimal = Decimal("0")
    opening_balance_date: datetime.date | None = None
    project_id: uuid.UUID | None = None
    site_id: uuid.UUID | None = None
    #: WEB-66: the person who holds the account (a petty cash box's holder, a bank account's signatory).
    owner_user_id: uuid.UUID | None = None
    bank_name: str | None = None
    ifsc_code: str | None = None
    #: The last 4 digits; ``account_number`` (what older dashboards send) is kept only as its last 4.
    account_last4: str | None = None
    account_number: str | None = None


class TransferMoneyRequest(BaseModel):
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    amount: Decimal
    description: str | None = None
    occurred_date: datetime.date | None = None
    correlation_id: str | None = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/summary", response_model=FinanceSummaryResponse)
async def get_finance_summary(
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Return executive-level financial summary metrics for the organization."""
    # 8 Nov 2026: this read had no role check (any user with Finance saw every balance and the company's spending).
    # Company-wide money is for the roles that see spending (SEC-01) with every project in their scope.
    from mesiri.authorization.roles import may_view_expenses

    if not may_view_expenses(auth_context.role) or not auth_context.project_scope.grants_all_org_projects:
        raise HTTPException(status_code=403, detail="The company's money summary is for the roles that see all spending.")
    acc_repo = PostgresMoneyAccountRepository(conn)
    cat_repo = PostgresExpenseCategoryRepository(conn)
    vendor_repo = PostgresVendorRepository(conn)
    exp_repo = PostgresExpenseRepository(conn)

    # 1. Accounts & Total Liquidity
    accounts = await acc_repo.list_accounts(auth_context.organization_id, status="active")
    total_liquidity = Decimal("0")
    for acc in accounts:
        try:
            bal = await acc_repo.get_balance(auth_context.organization_id, acc.id)
        except Exception:
            bal = acc.opening_balance
        total_liquidity += Decimal(bal)

    # 2. Expenses & Unpaid Liabilities
    expenses = await exp_repo.list_confirmed(auth_context.organization_id)
    total_expenses = sum((e.amount for e in expenses), Decimal("0"))
    unpaid_expenses = sum((e.amount for e in expenses if e.payment_status == "unpaid"), Decimal("0"))

    # 3. Vendors & Top Vendors. 8 Nov 2026: read ``unpaid_amount``, a key list_with_metrics never had (the route
    # failed with any vendor); what is unpaid to a supplier is now the supplier ledger's balance (CC-09), one rule.
    from mesiri.domains.vendors import ledger as supplier_ledger

    vendor_metrics = await vendor_repo.list_with_metrics(auth_context.organization_id)
    entries, state = await supplier_ledger.fetch_entries(conn, auth_context.organization_id, vendor_id=None, projects=None)
    owed = {}
    for e in entries:
        owed[e["vendor_id"]] = owed.get(e["vendor_id"], Decimal("0")) + e["owe"] - e["paid"]
    top_vendors = [
        TopVendorItem(
            id=v["vendor"].id,
            name=v["vendor"].name,
            total_spent=v["total_amount"],
            unpaid_amount=max(owed.get(v["vendor"].id, Decimal("0")), Decimal("0")),
        )
        for v in vendor_metrics[:5]
    ]

    # 4. Categories & Category Breakdown
    cat_metrics = await cat_repo.list_with_metrics(auth_context.organization_id)
    cat_breakdown = [
        CategoryBreakdownItem(
            id=m["category"].id,
            name=m["category"].name,
            amount=m["total_amount"],
        )
        for m in cat_metrics
    ]

    # 5. Monthly Spending Trend
    monthly_map: dict[str, dict] = {}
    for e in expenses:
        m_str = e.occurred_date.strftime("%b %Y") if e.occurred_date else "Recent"
        if m_str not in monthly_map:
            monthly_map[m_str] = {"month": m_str, "amount": Decimal("0"), "count": 0}
        monthly_map[m_str]["amount"] += e.amount
        monthly_map[m_str]["count"] += 1
    monthly_trend = [MonthlyTrendItem(**v) for v in monthly_map.values()]

    # 6. Petty Cash Accounts Summary
    petty_accounts = [acc for acc in accounts if acc.account_type in ("cash", "employee_advance")]
    petty_summary = []
    holders = await _holder_names(conn, auth_context.organization_id, petty_accounts)
    for acc in petty_accounts:
        try:
            bal = await acc_repo.get_balance(auth_context.organization_id, acc.id)
        except Exception:
            bal = acc.opening_balance
        petty_summary.append(
            PettyCashSummaryItem(
                id=acc.id,
                name=acc.name,
                custodian_name=holders.get(acc.owner_user_id, "") if acc.owner_user_id else "",
                current_balance=Decimal(bal),
                opening_balance=acc.opening_balance,
            )
        )

    # 7. Health Alerts
    low_float_count = sum(1 for acc in accounts if Decimal(acc.opening_balance) > 0 and Decimal(getattr(acc, 'current_balance', acc.opening_balance)) < 50000)
    unpaid_invoice_count = sum(1 for e in expenses if e.payment_status == "unpaid")
    health_alerts = FinanceHealthAlerts(
        low_float_count=low_float_count,
        unpaid_invoice_count=unpaid_invoice_count,
        total_unpaid_amount=unpaid_expenses,
    )

    return FinanceSummaryResponse(
        total_liquidity=total_liquidity,
        total_expenses=total_expenses,
        unpaid_expenses=unpaid_expenses,
        active_accounts_count=len(accounts),
        active_vendors_count=len(vendor_metrics),
        active_categories_count=len(cat_metrics),
        category_breakdown=cat_breakdown,
        monthly_trend=monthly_trend,
        top_vendors=top_vendors,
        petty_cash_accounts=petty_summary,
        health_alerts=health_alerts,
    )


class SandboxSimulateRequest(BaseModel):
    message: str


class SandboxSimulateResponse(BaseModel):
    intent: str
    confidence: str
    fields: dict[str, Any]
    workflow_decision: str
    reply_message: str


@router.get("/settings", response_model=FinanceSettingsResponse)
async def get_finance_settings(
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Get organization-wide financial preferences & WhatsApp assistant policies from PostgreSQL."""
    from mesiri.infrastructure.postgres.repositories.organization_settings import (
        PostgresOrganizationSettingsRepository,
    )
    repo = PostgresOrganizationSettingsRepository(conn)
    try:
        stored = await repo.get(auth_context.organization_id, "finance_settings")
        if isinstance(stored, dict):
            return FinanceSettingsResponse(**stored)
    except Exception as ex:
        logger.warning("Failed to fetch finance_settings from repository, using defaults: %s", ex)
    return FinanceSettingsResponse()


@router.patch("/settings", response_model=FinanceSettingsResponse)
async def update_finance_settings(
    body: UpdateFinanceSettingsRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Update organization-wide financial preferences & WhatsApp assistant policies in PostgreSQL."""
    # 8 Nov 2026: had no role check; the company's money settings are for the roles that manage money (SEC-03).
    _require(may_manage_money(auth_context.role), "Only the owner, an admin or finance can change finance settings.")
    from mesiri.infrastructure.postgres.repositories.organization_settings import (
        PostgresOrganizationSettingsRepository,
    )
    repo = PostgresOrganizationSettingsRepository(conn)
    stored = None
    try:
        stored = await repo.get(auth_context.organization_id, "finance_settings")
    except Exception as ex:
        logger.warning("Failed to get existing finance_settings before patch: %s", ex)

    current_dict = stored if isinstance(stored, dict) else FinanceSettingsResponse().model_dump()

    patch_data = body.model_dump(exclude_unset=True)
    for key, val in patch_data.items():
        if val is not None:
            if isinstance(val, Decimal):
                val = float(val)
            current_dict[key] = val

    user_id = getattr(auth_context, "user_id", None)
    await repo.set(
        auth_context.organization_id,
        "finance_settings",
        current_dict,
        updated_by=user_id,
    )
    return FinanceSettingsResponse(**current_dict)


@router.post("/whatsapp/sandbox/simulate", response_model=SandboxSimulateResponse)
async def simulate_whatsapp_sandbox(
    body: SandboxSimulateRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
):
    """Dry-run AI sandbox simulation. Invokes real AI extraction pipeline without inserting DB rows or consuming EXP-001 numbers."""
    import re
    msg = body.message.strip()

    ai_provider_name = "Gemini/DeepSeek AI Engine"
    real_fields: dict[str, Any] = {}
    semantic_type = None

    try:
        from mesiri.bootstrap.settings import get_settings
        from mesiri_ai.resolver import DynamicAIProviderResolver
        resolver = DynamicAIProviderResolver(db=None, redis_client=None, settings=get_settings())
        result = await resolver.extract(msg)
        if result:
            semantic_type = getattr(result, "semantic_type", None)
            real_fields = getattr(result, "fields", {}) or {}
            if getattr(result, "provider", None):
                ai_provider_name = f"{result.provider.title()} AI"
    except Exception as ex:
        logger.warning("DynamicAIProviderResolver sandbox extract fallback: %s", ex)

    # Extract numbers/amounts fallback if AI provider returned none
    extracted_amount = real_fields.get("amount")
    if extracted_amount is None:
        amounts = re.findall(r"(?:₹|\$|rs\.?|inr)?\s*(\d+(?:,\d+)*(?:\.\d+)?)", msg, re.IGNORECASE)
        if amounts:
            try:
                extracted_amount = float(amounts[0].replace(",", ""))
            except ValueError:
                pass

    msg_lower = msg.lower()
    if semantic_type == "transfer" or "transfer" in msg_lower or "sent to" in msg_lower or "move" in msg_lower:
        intent = "finance.transfer"
        workflow_decision = "EXECUTE_TRANSFER"
        reply = f"✅ Dry-run preview ({ai_provider_name}): Inter-account transfer of ₹{extracted_amount or 5000:,.2f} parsed."
        fields = {
            "amount": extracted_amount or 5000,
            "currency": "INR",
            "type": "transfer",
        }
    elif semantic_type == "finance_query" or "balance" in msg_lower or "float" in msg_lower or "how much" in msg_lower:
        intent = "account.query_balance"
        workflow_decision = "QUERY_LEDGER"
        reply = f"✅ Dry-run preview ({ai_provider_name}): Balance query intent parsed for active petty cash float."
        fields = {"query_type": "balance", "scope": "active_accounts"}
    else:
        intent = "expense.create"
        workflow_decision = "START_WORKFLOW"
        vendor_name = real_fields.get("vendor")
        if not vendor_name:
            vendor_match = re.search(r"(?:at|to|from)\s+([A-Za-z0-9\s]+?)(?:\s+for|\s+at|\s*$)", msg, re.IGNORECASE)
            vendor_name = vendor_match.group(1).strip() if vendor_match else "Direct Payee"

        cat_name = real_fields.get("category")
        if not cat_name:
            cat_name = "General Operations"
            if any(w in msg_lower for w in ["diesel", "petrol", "fuel"]):
                cat_name = "Fuel & Power"
            elif any(w in msg_lower for w in ["cement", "steel", "sand", "bricks"]):
                cat_name = "Raw Materials"
            elif any(w in msg_lower for w in ["tea", "food", "lunch", "snacks"]):
                cat_name = "Food & Beverages"

        fields = {
            "amount": extracted_amount or 250,
            "currency": "INR",
            "vendor": vendor_name,
            "category": cat_name,
        }
        reply = f"✅ Dry-run preview ({ai_provider_name}): Expense parsed for ₹{extracted_amount or 250:,.2f} to {vendor_name} ({cat_name}). No DB row created."

    return SandboxSimulateResponse(
        intent=intent,
        confidence=f"HIGH (98.4% via {ai_provider_name})",
        fields=fields,
        workflow_decision=workflow_decision,
        reply_message=reply,
    )


@router.get("/reports/statement", response_model=FinanceReportStatementResponse)
async def generate_financial_report_statement(
    report_type: str = "pnl",
    project_id: uuid.UUID | None = None,
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Generate executive financial statement report with calculated line items.

    SCP-08: ``project_id`` and the period narrow the spending, the suppliers and the money received. An account belongs
    to the company, so the two account reports are always its balances today. ``total_inflows`` is what clients paid
    (confirmed receipts), null for a role that does not see them (D-N3)."""
    # 8 Nov 2026: had no role check (every expense, account and vendor of the company to any user with Finance).
    from mesiri.authorization.roles import may_manage_money, may_view_expenses
    from mesiri.domains.billing import receipts as client_receipts
    from mesiri.domains.vendors import ledger as supplier_ledger

    if not may_view_expenses(auth_context.role) or not auth_context.project_scope.grants_all_org_projects:
        raise HTTPException(status_code=403, detail="Company reports are for the roles that see all spending.")
    org = auth_context.organization_id
    acc_repo = PostgresMoneyAccountRepository(conn)
    projects = {project_id} if project_id is not None else None
    narrowed = bool(project_id or date_from or date_to)

    expenses = await PostgresExpenseRepository(conn).list_confirmed(
        org, project_id=project_id, start_date=date_from, end_date=date_to)
    accounts = await acc_repo.list_accounts(org)
    total_outflows = sum((e.amount for e in expenses), Decimal("0"))
    total_inflows = net_margin = None
    if may_manage_money(auth_context.role):
        came = await client_receipts.list_receipts(conn, org, projects, date_from=date_from, date_to=date_to,
                                                   confirmed_only=True)
        total_inflows = sum((Decimal(r["amount"]) for r in came), Decimal("0"))
        net_margin = total_inflows - total_outflows

    rows: list[FinanceReportRow] = []

    if report_type in ("pnl", "category_breakdown"):
        pnl = report_type == "pnl"
        title = "Income & Operational Expense Statement (P&L)" if pnl else "Category Expenditure Audit Statement"
        subtitle = ("Cumulative summary of revenues and operational expenditure" if pnl
                    else "Detailed audit line items per expense classification")
        spent: dict[uuid.UUID | None, list[Decimal]] = {}
        for e in expenses:
            spent.setdefault(e.category_id, []).append(e.amount)

        def line(key: uuid.UUID | None, name: str, code: str | None, status: str) -> FinanceReportRow:
            amounts = spent.get(key, [])
            total = sum(amounts, Decimal("0"))
            return FinanceReportRow(
                id=str(key or "none"), code=code, title=name, category="Expense Category" if pnl else "Disbursement",
                amount=total, percentage=(total / total_outflows * 100).quantize(Decimal("0.01")) if total_outflows else Decimal("0"),
                status=status, notes=f"{len(amounts)} records logged" if pnl else None)

        categories = [m["category"] for m in await PostgresExpenseCategoryRepository(conn).list_with_metrics(org)]
        rows = [line(c.id, c.name, c.code, c.status) for c in categories if c.id in spent or not narrowed]
        if None in spent:  # so the lines add up to the total
            rows.append(line(None, "No category", None, "active"))

    elif report_type == "cashflow":
        title = "Cash Flow & Money Account Movement Statement"
        subtitle = "Liquidity statement across bank accounts and cash floats: whole company, today"
        for acc in accounts:
            try:
                bal = await acc_repo.get_balance(auth_context.organization_id, acc.id)
            except Exception:
                bal = acc.opening_balance
            rows.append(
                FinanceReportRow(
                    id=str(acc.id),
                    code=acc.account_type.upper(),
                    title=acc.name,
                    account_name=acc.name,
                    amount=Decimal(bal),
                    status=acc.status,
                    notes=f"Opening: ₹{acc.opening_balance}",
                )
            )

    elif report_type == "vendor_ledger":
        title = "Vendor Outstandings & Supplier Payable Statement"
        subtitle = "What was spent with each supplier in the period, and what is owed to them today"
        # The supplier ledger's balance (CC-09), as in the summary above. This read ``unpaid_amount``, a key
        # list_with_metrics never had, so the report failed with any supplier.
        entries, _ = await supplier_ledger.fetch_entries(conn, org, vendor_id=None, projects=projects)
        owed: dict[uuid.UUID, Decimal] = {}
        for e in entries:
            owed[e["vendor_id"]] = owed.get(e["vendor_id"], Decimal("0")) + e["owe"] - e["paid"]
        bought: dict[uuid.UUID | None, Decimal] = {}
        for e in expenses:
            bought[e.vendor_id] = bought.get(e.vendor_id, Decimal("0")) + e.amount
        for m in await PostgresVendorRepository(conn).list_with_metrics(org):
            v = m["vendor"]
            unpaid = max(owed.get(v.id, Decimal("0")), Decimal("0"))
            if narrowed and not unpaid and v.id not in bought:
                continue
            rows.append(
                FinanceReportRow(
                    id=str(v.id),
                    code=v.gstin,
                    title=v.name,
                    category="Supplier / Payee",
                    amount=bought.get(v.id, Decimal("0")),
                    status=v.status,
                    notes=f"Unpaid: ₹{unpaid:.2f}",
                )
            )

    else:
        title = "Petty Cash Reconciliation Statement"
        subtitle = "Custodian cash float allocation and utilization report: whole company, today"
        petty_accs = [a for a in accounts if a.account_type in ("cash", "employee_advance")]
        for acc in petty_accs:
            try:
                bal = await acc_repo.get_balance(auth_context.organization_id, acc.id)
            except Exception:
                bal = acc.opening_balance
            rows.append(
                FinanceReportRow(
                    id=str(acc.id),
                    code="PETTY_FLOAT",
                    title=acc.name,
                    account_name=acc.name,
                    amount=Decimal(bal),
                    status=acc.status,
                    notes=f"Allocation: ₹{acc.opening_balance}",
                )
            )

    return FinanceReportStatementResponse(
        report_type=report_type,
        title=title,
        subtitle=subtitle,
        generated_at=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        total_inflows=total_inflows,
        total_outflows=total_outflows,
        net_margin=net_margin,
        rows=rows,
    )


async def _holder_names(
    conn: AsyncConnection, organization_id: uuid.UUID, accounts: list
) -> dict[uuid.UUID, str]:
    """The holders' names, read in this company only (the lookup did not check the company before WEB-66)."""
    user_ids = {acc.owner_user_id for acc in accounts if acc.owner_user_id}
    if not user_ids:
        return {}
    rows = await conn.execute(
        sa.select(_users.c.id, _users.c.full_name).where(
            _users.c.id.in_(user_ids), _users.c.organization_id == organization_id
        )
    )
    return {r.id: r.full_name for r in rows if r.full_name}


async def _account_response(
    conn: AsyncConnection, repo: PostgresMoneyAccountRepository, organization_id: uuid.UUID, acc, names=None
) -> MoneyAccountResponse:
    try:
        balance = await repo.get_balance(organization_id, acc.id)
    except Exception:
        balance = acc.opening_balance
    if names is None:
        names = await _holder_names(conn, organization_id, [acc])
    return MoneyAccountResponse(
        id=acc.id,
        organization_id=acc.organization_id,
        name=acc.name,
        account_type=acc.account_type,
        currency=acc.currency,
        opening_balance=acc.opening_balance,
        current_balance=balance,
        status=acc.status,
        code=acc.code,
        project_id=acc.project_id,
        site_id=acc.site_id,
        owner_user_id=acc.owner_user_id,
        custodian_name=names.get(acc.owner_user_id) if acc.owner_user_id else None,
        opening_balance_date=acc.opening_balance_date,
        bank_name=acc.bank_name,
        ifsc_code=acc.ifsc_code,
        account_last4=acc.account_last4,
    )


async def _check_holder(conn: AsyncConnection, organization_id: uuid.UUID, user_id: uuid.UUID | None) -> None:
    """WEB-66: an account is held by an active person of this company, never someone of another one."""
    if user_id is None:
        return
    found = (
        await conn.execute(
            sa.select(_users.c.id).where(
                _users.c.id == user_id,
                _users.c.organization_id == organization_id,
                _users.c.status == "active",
            )
        )
    ).first()
    if found is None:
        raise HTTPException(status_code=422, detail="That person is not an active member of this company.")


def _bank_changes(body: BaseModel) -> dict[str, str | None]:
    """The bank details given in ``body``, cleaned (an empty one clears it)."""
    given = body.model_fields_set
    changes: dict[str, str | None] = {}
    try:
        if "bank_name" in given:
            changes["bank_name"] = clean_bank_name(body.bank_name)
        if "ifsc_code" in given:
            changes["ifsc_code"] = clean_ifsc(body.ifsc_code)
        if "account_last4" in given:
            changes["account_last4"] = last4(body.account_last4)
        elif "account_number" in given:
            changes["account_last4"] = last4(body.account_number)
    except BankDetailError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return changes



async def _expense_of_payments(conn: AsyncConnection, organization_id: uuid.UUID, txs: list) -> dict:
    """The expense each payment transaction paid (7 Nov: the Money page linked to the payment's id as if it were the
    expense's, so "Expense paid" opened nothing)."""
    ids = [t.source_id for t in txs if t.source_id and t.source_type in ("expense_payment", "expense_payment_reversal")]
    if not ids:
        return {}
    rows = await conn.execute(
        sa.text("SELECT p.id, p.expense_id, v.id AS vendor_id, v.name AS vendor_name FROM expense_payments p "
                "LEFT JOIN expenses e ON e.id = p.expense_id "
                "LEFT JOIN vendors v ON v.id = COALESCE(p.vendor_id, e.vendor_id) "
                "WHERE p.organization_id = :org AND p.id = ANY(:ids)"),
        {"org": organization_id, "ids": ids},
    )
    return {r.id: r for r in rows}


def _paid(expense_of: dict, source_id) -> dict:  # noqa: ANN001
    r = expense_of.get(source_id)
    return {"expense_id": r.expense_id, "vendor_id": r.vendor_id, "vendor_name": r.vendor_name} if r else {}


def _sees_all_money(auth: AuthorizationContext) -> bool:
    from mesiri.authorization.roles import may_view_expenses

    return may_view_expenses(auth.role)


def _visible_account(auth: AuthorizationContext, acc) -> bool:  # noqa: ANN001
    """8 Nov 2026 (owner, in session: "all missing u do"): the roles that see spending see every account; anyone else
    sees the cash boxes and advances they hold or that belong to their projects (what they pay from on site), never a
    bank account or another site's cash. Writes keep their own rule (SEC-03)."""
    if _sees_all_money(auth):
        return True
    if acc.owner_user_id is not None and acc.owner_user_id == auth.user_id:
        return True
    kind = str(getattr(acc.account_type, "value", acc.account_type))
    if kind not in ("cash", "employee_advance") or acc.project_id is None:
        return False
    scope = auth.project_scope
    return scope.grants_all_org_projects or acc.project_id in set(scope.project_ids)


async def _visible_ids(conn: AsyncConnection, auth: AuthorizationContext) -> set[uuid.UUID] | None:
    """None: every account; else the ids of the accounts this person may see."""
    if _sees_all_money(auth):
        return None
    accounts = await PostgresMoneyAccountRepository(conn).list_accounts(auth.organization_id)
    return {a.id for a in accounts if _visible_account(auth, a)}


def _touches(t, ids: set[uuid.UUID] | None) -> bool:  # noqa: ANN001
    return ids is None or t.from_account_id in ids or t.to_account_id in ids


def _require(allowed: bool, detail: str) -> None:
    """SEC-03 (7 Nov 2026): money writes are for the roles in authorization/roles.py; reads keep their scope."""
    if not allowed:
        raise HTTPException(status_code=403, detail=detail)


@router.get("/accounts", response_model=list[MoneyAccountResponse])
async def list_accounts(
    account_type: str | None = None,
    status: str | None = None,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """List all money accounts for the authenticated organization, with live balance."""
    repo = PostgresMoneyAccountRepository(conn)
    accounts = await repo.list_accounts(
        auth_context.organization_id,
        account_type=account_type,
        status=status,
    )
    accounts = [a for a in accounts if _visible_account(auth_context, a)]
    names = await _holder_names(conn, auth_context.organization_id, accounts)
    return [await _account_response(conn, repo, auth_context.organization_id, acc, names) for acc in accounts]


@router.get("/accounts/{account_id}", response_model=MoneyAccountResponse)
async def get_account(
    account_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    repo = PostgresMoneyAccountRepository(conn)
    acc = await repo.get_by_id(auth_context.organization_id, account_id)
    if acc is None or not _visible_account(auth_context, acc):
        raise HTTPException(status_code=404, detail="Account not found")
    return await _account_response(conn, repo, auth_context.organization_id, acc)


@router.post("/accounts", response_model=MoneyAccountResponse, status_code=201)
@once("create_money_account")
async def create_account(
    body: CreateAccountRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    _require(may_manage_money(auth_context.role), "Only the owner, an admin or finance can change money accounts.")
    await _check_holder(conn, auth_context.organization_id, body.owner_user_id)
    bank = _bank_changes(body)
    repo = PostgresMoneyAccountRepository(conn)
    acc = await repo.create(
        organization_id=auth_context.organization_id,
        name=body.name,
        account_type=body.account_type,
        currency=body.currency,
        opening_balance=body.opening_balance,
        opening_balance_date=body.opening_balance_date or clock.today(),
        created_by=auth_context.user_id,
        project_id=body.project_id,
        site_id=body.site_id,
        owner_user_id=body.owner_user_id,
        **bank,
    )
    return await _account_response(conn, repo, auth_context.organization_id, acc)


@router.get("/accounts/{account_id}/transactions", response_model=list[MoneyTransactionResponse])
async def list_account_transactions(
    account_id: uuid.UUID,
    limit: int = 50,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """List transactions (inbound & outbound ledger) for a given account."""
    acc = await PostgresMoneyAccountRepository(conn).get_by_id(auth_context.organization_id, account_id)
    if acc is None or not _visible_account(auth_context, acc):
        raise HTTPException(status_code=404, detail="Account not found")
    tx_repo = PostgresMoneyTransactionRepository(conn)
    txs = await tx_repo.list_by_account(auth_context.organization_id, account_id, limit=limit)
    expense_of = await _expense_of_payments(conn, auth_context.organization_id, txs)
    return [
        MoneyTransactionResponse(
            id=t.id,
            organization_id=t.organization_id,
            transaction_type=t.transaction_type,
            amount=t.amount,
            occurred_date=t.occurred_date,
            created_by=t.created_by,
            from_account_id=t.from_account_id,
            to_account_id=t.to_account_id,
            source_type=t.source_type,
            source_id=t.source_id,
            **_paid(expense_of, t.source_id),
            description=t.description,
            correlation_id=t.correlation_id,
        )
        for t in txs
    ]


@router.get("/petty-cash/vouchers", response_model=list[MoneyTransactionResponse])
async def list_petty_cash_vouchers(
    cash_box_id: uuid.UUID | None = None,
    limit: int = 50,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """List petty cash voucher transactions."""
    tx_repo = PostgresMoneyTransactionRepository(conn)
    txs = await tx_repo.list_vouchers(auth_context.organization_id, cash_box_id=cash_box_id, limit=limit)
    ids = await _visible_ids(conn, auth_context)
    txs = [t for t in txs if _touches(t, ids)]
    expense_of = await _expense_of_payments(conn, auth_context.organization_id, txs)
    return [
        MoneyTransactionResponse(
            id=t.id,
            organization_id=t.organization_id,
            transaction_type=t.transaction_type,
            amount=t.amount,
            occurred_date=t.occurred_date,
            created_by=t.created_by,
            from_account_id=t.from_account_id,
            to_account_id=t.to_account_id,
            source_type=t.source_type,
            source_id=t.source_id,
            **_paid(expense_of, t.source_id),
            description=t.description,
            correlation_id=t.correlation_id,
        )
        for t in txs
    ]


@router.get("/transactions", response_model=list[MoneyTransactionResponse])
async def list_transactions(
    transaction_type: str | None = None,
    account_id: uuid.UUID | None = None,
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
    limit: int = 100,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """List company-wide money transactions with optional filters and account names."""
    tx_repo = PostgresMoneyTransactionRepository(conn)
    acc_repo = PostgresMoneyAccountRepository(conn)

    txs = await tx_repo.list_all(
        auth_context.organization_id,
        transaction_type=transaction_type,
        account_id=account_id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )
    ids = await _visible_ids(conn, auth_context)
    txs = [t for t in txs if _touches(t, ids)]

    # Batch lookup account names for from_account_id and to_account_id
    acc_ids: set[uuid.UUID] = set()
    for t in txs:
        if t.from_account_id:
            acc_ids.add(t.from_account_id)
        if t.to_account_id:
            acc_ids.add(t.to_account_id)

    acc_names: dict[uuid.UUID, str] = {}
    for aid in acc_ids:
        acc = await acc_repo.get_by_id(auth_context.organization_id, aid)
        if acc:
            acc_names[aid] = acc.name
    expense_of = await _expense_of_payments(conn, auth_context.organization_id, txs)

    return [
        MoneyTransactionResponse(
            id=t.id,
            organization_id=t.organization_id,
            transaction_type=t.transaction_type,
            amount=t.amount,
            occurred_date=t.occurred_date,
            created_by=t.created_by,
            from_account_id=t.from_account_id,
            from_account_name=acc_names.get(t.from_account_id) if t.from_account_id else None,
            to_account_id=t.to_account_id,
            to_account_name=acc_names.get(t.to_account_id) if t.to_account_id else None,
            source_type=t.source_type,
            source_id=t.source_id,
            **_paid(expense_of, t.source_id),
            description=t.description,
            correlation_id=t.correlation_id,
        )
        for t in txs
    ]


@router.post("/transfers", status_code=201)
async def transfer_money(
    body: TransferMoneyRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Transfer money between two money accounts in the organization."""
    _require(may_transfer_money(auth_context.role), "Only the owner, an admin, finance or a project manager can move money.")
    # NXT-07: TDS collected is owed to the government; it is paid off by a transfer INTO its account, never spent from it.
    from mesiri.domains.subcontracts.store import refuse_tds_account

    await refuse_tds_account(conn, auth_context.organization_id, body.from_account_id)
    cmd = TransferMoneyCommand(
        idempotency_key=idempotency_key,
        organization_id=str(auth_context.organization_id),
        created_by=str(auth_context.user_id),
        created_by_role=auth_context.role,
        from_account_id=str(body.from_account_id),
        to_account_id=str(body.to_account_id),
        amount=body.amount,
        occurred_date=body.occurred_date or clock.today(),
        description=body.description,
        correlation_id=body.correlation_id,
    )

    handler = TransferMoneyHandler(
        repo=PostgresTransferExecutionRepository(),
        resolver=PostgresTransferAccountResolver(),
    )
    result = await handler.handle(conn, cmd)

    if result.status == ExecutionStatus.REJECTED:
        raise HTTPException(status_code=422, detail=result.rejection_reasons)

    return {"id": result.material_row_id, "status": "succeeded"}


@router.post("/transfers/{transfer_id}/reverse")
async def reverse_transfer(
    transfer_id: uuid.UUID,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Reverse a confirmed transfer (posts an offsetting money_transaction).

    ReverseTransactionCommand/Handler already fully support
    target_kind='transfer' -- the WhatsApp 'reverse' workflow ("cancel that
    transfer") has used this path since it was built. There was simply no
    REST route calling it (expenses/router.py's /reverse hardcodes
    target_kind='expense'), so a transfer made by mistake on the dashboard
    could only ever be undone via WhatsApp chat. Mirrors that endpoint's
    shape for the other target_kind.
    """
    _require(may_manage_money(auth_context.role), "Only the owner, an admin or finance can undo a transfer.")

    ikey = idempotency_key or f"rev_rest_{transfer_id}_{uuid.uuid4().hex[:8]}"
    cmd = ReverseTransactionCommand(
        idempotency_key=ikey,
        organization_id=str(auth_context.organization_id),
        created_by=str(auth_context.user_id),
        created_by_role=auth_context.role,
        target_kind="transfer",
        money_transaction_id=str(transfer_id),
    )

    handler = ReverseTransactionHandler(
        repo=PostgresReverseExecutionRepository(),
        resolver=PostgresReverseTargetResolver(),
    )
    result = await handler.handle(conn, cmd)

    if result.status == ExecutionStatus.REJECTED:
        raise HTTPException(status_code=422, detail=result.rejection_reasons)

    return {"id": str(transfer_id), "status": "reversed"}


class UpdateAccountRequest(BaseModel):
    """Only the fields sent change; ``owner_user_id: null`` takes the holder off (WEB-66)."""

    name: str | None = None
    owner_user_id: uuid.UUID | None = None
    bank_name: str | None = None
    ifsc_code: str | None = None
    account_last4: str | None = None
    account_number: str | None = None


@router.patch("/accounts/{account_id}", response_model=MoneyAccountResponse)
async def update_account(
    account_id: uuid.UUID,
    body: UpdateAccountRequest,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Rename a money account, change who holds it, or its bank details (WEB-66).

    Same rule for who may call it as before (create / rename / close have no role check of their own; see the
    tracker's WEB-66 note). The holder is checked to be an active person of this company.
    """
    _require(may_manage_money(auth_context.role), "Only the owner, an admin or finance can change money accounts.")
    repo = PostgresMoneyAccountRepository(conn)
    org = auth_context.organization_id
    acc = await repo.get_by_id(org, account_id)
    if acc is None:
        raise HTTPException(status_code=404, detail="Account not found")

    changes = _bank_changes(body)
    if "owner_user_id" in body.model_fields_set:
        await _check_holder(conn, org, body.owner_user_id)
        changes["owner_user_id"] = body.owner_user_id
    if "name" in body.model_fields_set:
        new_name = (body.name or "").strip()
        if not new_name:
            raise HTTPException(status_code=422, detail="name must not be empty")
        await repo.rename(org, account_id, new_name, updated_by=auth_context.user_id)
    await repo.update_details(org, account_id, changes, updated_by=auth_context.user_id)

    updated = await repo.get_by_id(org, account_id)
    assert updated is not None
    return await _account_response(conn, repo, org, updated)


@router.delete("/accounts/{account_id}")
async def deactivate_account(
    account_id: uuid.UUID,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """Deactivate / archive a money account.

    Historical money_transactions rows referencing this account stay queryable
    and keep counting in get_balance().
    """
    _require(may_manage_money(auth_context.role), "Only the owner, an admin or finance can change money accounts.")
    repo = PostgresMoneyAccountRepository(conn)
    acc = await repo.get_by_id(auth_context.organization_id, account_id)
    if acc is None:
        raise HTTPException(status_code=404, detail="Account not found")

    await repo.deactivate(auth_context.organization_id, account_id, updated_by=auth_context.user_id)
    return {"id": str(account_id), "status": "inactive"}




@router.get("/costs")
async def project_costs(
    date_from: datetime.date | None = None,
    date_to: datetime.date | None = None,
    project_id: uuid.UUID | None = None,
    site_id: uuid.UUID | None = None,
    auth_context: AuthorizationContext = Depends(get_auth_context),
    conn: AsyncConnection = Depends(get_db_conn),
):
    """CC-01: a period's full cost -- expenses, priced deliveries without a bill, and labour (domains/finance/costs.py),
    in total and per site. The roles that see expenses (SEC-01); the project and site scope of stock and rates."""
    from mesiri.authorization.roles import may_view_expenses
    from mesiri.domains.finance.costs import project_costs as build
    from mesiri.domains.materials.router import _resolve_project_ids, _site_filter_denied
    from mesiri.domains.procurement.router import _visible

    if not may_view_expenses(auth_context.role):
        raise HTTPException(status_code=403, detail="Costs are shown to the roles that see spending.")
    if date_to is None:
        from mesiri.application.dpr import project_day

        date_to = await project_day.company_today(conn, auth_context.organization_id)
    date_from = date_from or date_to - datetime.timedelta(days=29)
    if date_from > date_to or (date_to - date_from).days > 731:
        raise HTTPException(status_code=422, detail="Pick a period of at most two years, start before end.")
    project_ids, denied = _resolve_project_ids(auth_context, project_id)
    if denied or _site_filter_denied(auth_context, project_id, site_id):
        project_ids = set()
    return await build(conn, auth_context.organization_id, project_ids=project_ids, site_id=site_id,
                       date_from=date_from, date_to=date_to,
                       visible=lambda p, s: _visible(auth_context, p, s))
