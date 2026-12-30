"""MOB-12: ``@once`` adds only an optional header to a route; body, path and the usual dependencies stay as they were."""

from __future__ import annotations

import pytest

from mesiri.http.app import create_app

ROUTES = [
    ("/procurement/requests", "RequestCreate"),
    ("/procurement/orders", "OrderCreate"),
    ("/procurement/orders/{order_id}/receive", "Receive"),
    ("/procurement/returns", "ReturnIn"),
    ("/procurement/rfqs", "RfqCreate"),
    ("/subcontracts/work-orders", "WorkOrderIn"),
    ("/subcontracts/work-orders/{wo_id}/measurements", "MeasurementIn"),
    ("/subcontracts/work-orders/{wo_id}/bills", "BillIn"),
    ("/subcontracts/work-orders/{wo_id}/advance", "AdvanceIn"),
    ("/expenses/{expense_id}/payments", "PayExpenseRequest"),
    ("/finance/vendors/{vendor_id}/payments", "PayVendorRequest"),
    ("/billing/receipts", "ReceiptIn"),
    ("/materials/stock-counts", "CountStart"),
    ("/tasks", "TaskIn"),
    ("/equipment", "MachineCreate"),
    ("/equipment/hire-bills", "BillIn"),
]


@pytest.fixture(scope="module")
def paths() -> dict:
    return create_app().openapi()["paths"]


@pytest.mark.parametrize(("path", "body"), ROUTES)
def test_the_route_takes_the_key_and_its_body(paths, path, body):
    post = paths[path]["post"]
    shape = post["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    assert shape.endswith(body)
    headers = [p for p in post.get("parameters", []) if p["in"] == "header" and p["name"] == "Idempotency-Key"]
    assert len(headers) == 1 and headers[0]["required"] is False
    assert {p["name"] for p in post.get("parameters", []) if p["in"] == "path"} == {
        part[1:-1] for part in path.split("/") if part.startswith("{")}
    assert not [p for p in post.get("parameters", []) if p["in"] == "query"]
