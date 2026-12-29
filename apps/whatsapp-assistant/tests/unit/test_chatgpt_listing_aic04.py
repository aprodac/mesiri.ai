"""AIC-04: what OpenAI's review reads: each tool's safety labels, no tax or bank numbers in an answer, and a package
and public pages that agree with the real tools and can't be published with a fact missing."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

import ai_connector.mcp as mcp_module

PLUGIN = Path(__file__).resolve().parents[4] / "tools" / "chatgpt-plugin"


@pytest.fixture(scope="module")
def tools():
    from agent_api.app import build_api_app

    return mcp_module.connector_tools(build_api_app(database=None))


@pytest.fixture(scope="module")
def build():
    spec = importlib.util.spec_from_file_location("chatgpt_plugin_build", PLUGIN / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _facts(build) -> dict:
    f = {k: (v if v or not isinstance(v, str) else "x") for k, v in build.facts().items()}
    return f | {"service_providers_confirmed": True, "website_url": "https://example.in",
                "demo_recording_url": "https://example.in/v", "legal_name": "Example & Co"}


def test_labels_a_write_is_destructive_unless_it_only_adds(tools) -> None:
    labels = {t.name: mcp_module._tool_listing(t)["annotations"] for t in tools.values()}
    assert all(type(a[h]) is bool for a in labels.values() for h in ("readOnlyHint", "destructiveHint", "openWorldHint"))
    # changes, decisions, payments, cancels, and one nobody has listed yet
    for name in ("change_order", "update_project", "correct_work", "pay_supplier", "undo_receipt", "cancel_order",
                 "reject_subcontract_bill", "send_dpr"):
        assert labels[name]["destructiveHint"] is True, name
    for name in ("record_receipt", "record_work", "list_projects"):
        assert labels[name]["destructiveHint"] is False, name
    # nothing that changes an existing record in place is called additive
    assert not [t.name for t in tools.values() if t.method in ("PATCH", "PUT", "DELETE") and t.name in mcp_module.ONLY_ADDS]
    assert {n for n, a in labels.items() if a["openWorldHint"]} == mcp_module.REACHES_OUT
    # every name in the tables is a real writing tool
    for table in (mcp_module.ONLY_ADDS, mcp_module.REACHES_OUT, mcp_module.MONEY_WORDS):
        assert not [n for n in table if n not in tools or not tools[n].is_write]


def test_a_payment_tool_says_it_moves_no_money(tools) -> None:
    for name in mcp_module.MONEY_WORDS:
        assert "does not move any money" in mcp_module._description(tools[name])


def test_tax_and_bank_numbers_never_leave() -> None:
    got = mcp_module.without_private({"name": "Kerala Steels", "GSTIN": "32ABCDE1234F1Z5", "phone": "98", "lines": [
        {"vendor_gstin": "x", "ifsc_code": "y", "account_last4": "1234", "pan": "z", "amount": 5, "company": "a"}]})
    assert got == {"name": "Kerala Steels", "phone": "98", "lines": [{"amount": 5, "company": "a"}]}


def test_the_package_keeps_openais_limits_and_names_real_tools(tools, build) -> None:
    m = build.manifest(_facts(build))
    assert "{{" not in json.dumps(m)
    openai = m["extensions"]["com.openai"]
    ui = openai["interface"]
    assert len(ui["displayName"]) <= 30 and len(ui["shortDescription"]) <= 30 and len(ui["longDescription"]) <= 4000
    assert len(m["description"]) <= 1024 and len(ui["defaultPrompt"]) <= 3 and all(len(p) <= 128 for p in ui["defaultPrompt"])
    assert all(ui[k].startswith("https://") for k in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"))
    cases = openai["review"]["test_cases"]
    assert len(cases["positive"]) == 5 and len(cases["negative"]) == 3
    for case in cases["positive"]:
        assert set(case["tools_triggered"].split(", ")) <= set(tools), case
    # the refusals are true: nothing deletes a project
    assert not [t.name for t in tools.values() if t.method == "DELETE" and t.path.startswith("/projects")]


def test_pages_cannot_be_published_with_a_fact_missing(build) -> None:
    f = _facts(build)
    assert build.missing(f, for_zip=True) == []
    assert "support_email" in build.missing(f | {"support_email": " "}, for_zip=False)[0]
    assert build.missing(f | {"service_providers_confirmed": False}, for_zip=False)
    for name in build.PAGES:
        text = build.page(name, f, draft=False)
        assert not re.search(r"\{\{|<mark>|Draft to check", text) and "Example &amp; Co" in text
