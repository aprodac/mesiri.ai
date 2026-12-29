"""AIC-06: the parts of an AI-app entry that need no database: the checks, the photo's address, the card."""

from __future__ import annotations

import io

import pytest

from ai_connector import card, entries, photos
from mesiri.domains.ai_entries import rules


@pytest.mark.parametrize(("said", "body", "missing"), [
    ("50 bags cement came", {"quantity": 50}, []),
    ("aaru mason vannu", {"lines": [{"trade": "mason", "headcount": 6}]}, []),
    ("1,250 for diesel", {"amount": 1250}, []),
    ("50 bags", {"quantity": 60}, ["60"]),
])
def test_numbers_not_in_their_words(said, body, missing) -> None:
    assert entries.numbers_not_said(said, body) == missing


def test_near_names() -> None:
    assert entries.near("Malabar Trader", ["Malabar Traders", "KTM"]) == "Malabar Traders"
    assert entries.near("malabar traders", ["Malabar Traders"]) is None  # the same one
    assert entries.near("Sand", ["Cement", "Steel"]) is None


@pytest.mark.parametrize("url", [
    "http://files.oaiusercontent.com/x", "https://oaiusercontent.com.evil.test/x", "https://evil.test/x",
    "https://169.254.169.254/latest", "https://files.oaiusercontent.com:8443/x", "https://a@files.oaiusercontent.com/x",
    "https://evil.test/?h=files.oaiusercontent.com", "https://eviloaiusercontent.com/x", "", "https://[bad"])
def test_photo_addresses_refused(url) -> None:
    assert photos.address_allowed(url) is False


async def test_photo_fetch_follows_no_redirect() -> None:
    import httpx

    assert photos.address_allowed("https://files.oaiusercontent.com/file?sig=1")
    moved = httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "https://evil.test/"}))
    with pytest.raises(ValueError):
        await photos.fetch("https://files.oaiusercontent.com/x", transport=moved)


def test_photo_is_made_small_and_other_files_refused() -> None:
    from PIL import Image

    out = io.BytesIO()
    Image.effect_noise((3000, 3000), 90).save(out, "PNG")
    data, kind = photos.fit(out.getvalue())
    assert kind == "image/jpeg" and len(data) <= photos.BILL_MAX_BYTES
    with pytest.raises(ValueError):
        photos.fit(b"<svg onload=alert(1)>")


def test_the_card_is_one_page_with_no_outside_call_and_no_raw_html() -> None:
    page = card.contents()["text"]
    assert "innerHTML" not in page and "<script src" not in page and "<link" not in page
    assert card.contents()["mimeType"] == "text/html;profile=mcp-app"


def test_who_checks_what() -> None:
    assert rules.review_group("record_receipt") == "site" and rules.review_group("pay_supplier") == "money"
    assert rules.may_review("PROJECT_MANAGER", "expense") and not rules.may_review("PROJECT_MANAGER", "money")
    assert rules.groups_for("SITE_ENGINEER") == [] and rules.groups_for("FINANCE") == ["expense", "money"]
    assert rules.office_only("SITE_ENGINEER", "pay_wages") and not rules.office_only("FINANCE", "pay_wages")


def test_every_named_tool_exists() -> None:
    from agent_api.tools import ALLOWED

    writes = {a.name for a in ALLOWED if a.method != "GET"}
    assert writes >= rules.NOT_REVIEWED | rules.OFFICE_ONLY | rules._MONEY_TOOLS | rules._EXPENSE_TOOLS


def test_how_an_entry_reads() -> None:
    assert entries._value("amount", 1250000) == "₹12,50,000" and entries._value("amount", 99.5) == "₹99.50"
    assert entries._value("occurred_date", "2026-12-20") == "20 Dec 2026"
    assert rules.summary([{"label": "Mason", "value": "6", "row": True}, {"label": "Day", "value": "20 Dec 2026"}]) \
        == "Mason 6 · 20 Dec 2026"
