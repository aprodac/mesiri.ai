"""WA-119: the API the agent calls, inside the process that handles the message.

WhatsApp messages are handled by the ARQ worker, which has no web app. This
builds one with exactly the dashboard routers the agent's tools use, on the
worker's own database pool (``get_db_conn`` reads ``app.state.container.material_db``),
so a tool call runs the dashboard's code, auth and company checks with no network hop.
"""

from __future__ import annotations

import importlib
from functools import cached_property
from typing import Any

from fastapi import FastAPI

#: The routers behind ``tools.ALLOWED``. A tool whose route is not served here
#: fails ``build_tools`` (and the test), never a customer's message.
#: The same modules the live app (runtime/lifecycle.py) mounts for these paths:
#: /projects is the assistant's own ``projects.router`` there, not the backend's.
API_ROUTERS: tuple[str, ...] = (
    "projects.router",
    "mesiri.domains.materials.router",
    "mesiri.domains.procurement.router",  # PRC-22: material requests (what a site asks for)
    "mesiri.domains.procurement.orders_router",  # PRC-23: a saved delivery put on its purchase order
    "mesiri.domains.procurement.rfqs_router",  # PRC-44: quotations (ask suppliers, record quotes, compare, award)
    "mesiri.domains.procurement.returns_router",  # PRC-46: material sent back to a supplier, its debit note
    "mesiri.domains.timeline.router",
    "mesiri.domains.workforce.router",
    "mesiri.domains.progress.router",
    "mesiri.domains.expenses.router",
    "mesiri.domains.finance.router",
    "mesiri.domains.vendors.router",  # WA-201: the vendor list, so a known vendor is never added twice
    "mesiri.domains.subcontracts.router",  # NXT-05..07: work orders, measurement, subcontract bills
    "mesiri.domains.partner.router",  # NXT-16: the subcontractor's own routes (partner tools only)
    "mesiri.domains.dpr.router",
    "mesiri.domains.equipment.router",  # NXT-11: machines, their day logs, hire check
    "mesiri.domains.schedule.router",  # ST-04: the project schedule (Gantt)
    "mesiri.domains.materials.plan_router",  # MP-04: the material plan (what to order and when)
    "mesiri.domains.materials.stock_count_router",  # PRC-48: the physical stock count ("count: cement 92 bags")
    "mesiri.domains.materials.stock_levels_router",  # PRC-47: minimum stock per site, what is below it
    "mesiri.domains.places.router",  # LP-04: floors and rooms, what is left on a floor
    "mesiri.domains.documents.router",  # DOC-05, DR-08: find a document, what the drawings say
    "mesiri.domains.costing.router",  # CC-11: cost control (green / red, budget vs actual, labour on BOQ lines)
    "mesiri.domains.billing.router",  # NXT-03: RA bills, money received from clients, what they owe
    "mesiri.domains.accounts.router",  # UXA-10: will the cash last the next 30 days (tool `cash_ahead`)
    "mesiri.domains.tasks.router",  # TSK-04: tasks on WhatsApp (give, list, done with a photo)
    "mesiri.domains.workforce.pay_router",  # LW-07: advances, wage sheets, labour teams
    "mesiri.domains.approvals.router",  # NXT-08: "what is waiting for me?" (tool `waiting`)
    "mesiri.domains.reports.period.router",  # PRC-19/20: the weekly / monthly report and the owner's brief
    "mesiri.domains.admin.my_requests_router",  # request 230: the person's own requests
    "mesiri.domains.identity.preferences_router",  # WA-169: the reply language they chose
    "dpr_preview.router",  # WA-311: a day's DPR as its document (the dashboard's own), for "send me today's report"
)


class _Container:
    """What the routers' dependencies read from ``app.state.container``: the worker's database pool
    (``get_db_conn``, ``modules._database_for``) and the object storage (``get_object_storage``).

    [285] (live, 11 Nov): only the database was here, so every route that takes the storage dependency (the period
    report, and DPR, materials, expenses, progress, tasks, workforce, places, documents, orders, returns) raised
    AttributeError -> 500 -> the person read "could not check it right now". The storage is the worker's own when it
    hands one in, else built once from the same settings the dashboard's app uses."""

    def __init__(self, database: Any, object_storage: Any = None) -> None:
        self.material_db = database
        if object_storage is not None:
            self.__dict__["object_storage"] = object_storage

    @cached_property
    def object_storage(self) -> Any:
        from mesiri.bootstrap.settings import get_settings
        from mesiri.infrastructure.objectstorage import build_object_storage

        return build_object_storage(get_settings())


def build_api_app(database: Any, object_storage: Any = None) -> FastAPI:
    from mesiri.infrastructure.postgres.tenant import TenantResetMiddleware

    app = FastAPI(title="Mesiri API (agent)")
    # [282]: the API app v3 actually calls (the worker builds its own); a bad value is a 422 here too.
    from mesiri.http import db_errors

    db_errors.install(app)
    app.add_middleware(TenantResetMiddleware)
    # ADM-01: changes made on WhatsApp go in the company's activity log too.
    from mesiri.http.activity import ActivityRecorder

    app.add_middleware(ActivityRecorder, source="whatsapp", fastapi_app=app)
    for module in API_ROUTERS:
        app.include_router(importlib.import_module(module).router)
    app.state.container = _Container(database, object_storage)
    return app
