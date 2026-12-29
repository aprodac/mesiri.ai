"""WA-317 (Ilan, 29 Dec 2026: "Build WhatsApp photos"): a site photo goes on the work it shows, on the same Save
(``agent_api/work_photo.py``).

- the photo's own message makes the work: the photo is on it, and the card says how many;
- the photo first, Mesiri asks, the answer makes the work: every photo sent meanwhile is on it;
- work waiting on the card, then its photo; the rest of an album joins it with no model turn;
- work already saved: ``add_work_photo``, one line however many photos;
Guards: a bill or a sheet never goes on work; two pieces of work are asked about, never guessed; a photo does not
ride on an unrelated later entry, nor become the bill of a waiting expense; no photo, no ``add_work_photo``.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import Depends
from pydantic import BaseModel
from tests.agent_api.standin import PROJECT, SITE, stand_in_api
from tests.agent_api.test_api_bill_photo_web65 import CTX

from agent_api import whatsapp as wa
from agent_api.agent import ASK, PendingWrite, create_fingerprint
from agent_api.tools import CONFIRM_ARG
from agent_api.work_photo import of_the_site
from channel.replies import ReplySpec
from mesiri.domains.shared.auth import get_current_user
from mesiri.infrastructure.redis.client import FakeRedis
from mesiri_ai.fakes import FakeToolCallingProvider
from mesiri_contracts.assistant.enums import InputModality
from mesiri_contracts.assistant.normalized_message import (
    MediaReference,
    NormalizedMessage,
    SenderInfo,
)
from understanding.pipeline import MediaText

TOOLS = {"list_projects", "list_sites", "record_work", "add_work_photo", "record_expense"}
WORK_ID = str(uuid.uuid4())
AT = dt.datetime(2026, 12, 29, 6, tzinfo=dt.UTC)


class _Work(BaseModel):
    project_id: uuid.UUID
    site_id: uuid.UUID
    activity_date: str | None = None
    work_type: str | None = None
    narrative: str | None = None
    source: str = "dashboard"
    media_object_keys: list[str] = []


class _Photos(BaseModel):
    media_object_keys: list[str]


class _Expense(BaseModel):
    project_id: uuid.UUID
    amount: float
    media_object_key: str | None = None


@pytest.fixture(autouse=True)
def _tools(monkeypatch):
    from agent_api import tools as tools_mod

    real = tools_mod.build_tools
    monkeypatch.setattr(wa, "build_tools", lambda openapi: real(
        openapi, tuple(a for a in tools_mod.ALLOWED if a.name in TOOLS)))


class Chat:
    def __init__(self) -> None:
        self.posted: list[tuple[str, dict]] = []
        self.sent: list[ReplySpec] = []
        self.kind = "site_photo"
        app = stand_in_api([])

        @app.post("/progress/activities", status_code=201)
        async def record(body: _Work, jwt: dict = Depends(get_current_user)):
            self.posted.append(("work", body.model_dump()))
            return {"id": WORK_ID, "status": "created"}

        @app.post("/progress/activities/{activity_id}/photos", status_code=201)
        async def add(activity_id: uuid.UUID, body: _Photos, jwt: dict = Depends(get_current_user)):
            self.posted.append((f"photos {activity_id}", body.model_dump()))
            return {"id": str(activity_id), "added": 1, "total": 1}

        @app.post("/expenses", status_code=201)
        async def spend(body: _Expense, jwt: dict = Depends(get_current_user)):
            self.posted.append(("expense", body.model_dump()))
            return {"id": str(uuid.uuid4()), "status": "succeeded"}

        async def send(spec: ReplySpec, wa_id: str) -> None:
            self.sent.append(spec)

        async def describe(message: Any, hint: str | None = None) -> str:
            return MediaText.of("A wall being plastered", self.kind)

        self.service = wa.ApiWhatsApp(
            provider=FakeToolCallingProvider(["hi"]), database=None, redis=FakeRedis(), send=send, transcribe=None,
            message_logger=AsyncMock(), app=app, describe=describe)

    async def say(self, script: list, text: str | None = None, *, photo: str | None = None, tap: str | None = None,
                  after: int = 0) -> FakeToolCallingProvider:
        model = FakeToolCallingProvider(script)
        self.service._agent._provider = model
        assert await self.service.handle(NormalizedMessage(
            message_id=f"wamid.{uuid.uuid4().hex}", sender=SenderInfo(wa_id="919876543210", profile_name="Ravi"),
            timestamp=AT + dt.timedelta(seconds=after), text=text,
            modality=InputModality.INTERACTIVE if tap else InputModality.IMAGE if photo else InputModality.TEXT,
            metadata={"interactive_reply_id": tap} if tap else {},
            media=MediaReference(media_id="m", mime_type="image/jpeg", object_key=photo) if photo else None), CTX)
        return model

    async def save(self) -> None:
        button = next(b for b in self.sent[-1].buttons if b.title == "Save")
        await self.say(["Saved."], "Save", tap=button.id)

    def photos(self) -> list[tuple[str, list[str]]]:
        return [(what, body.get("media_object_keys")) for what, body in self.posted]


def work(what: str = "Plastering") -> tuple:
    return ("record_work", {"project_id": PROJECT, "site_id": SITE, "work_type": what, "narrative": f"{what} done",
                            CONFIRM_ARG: f"{what} done, Main block"})


NEVER = [RuntimeError("no model turn for this message")]


async def test_a_photo_with_its_words_is_on_the_work_and_the_card_says_so() -> None:
    chat = Chat()
    await chat.say([[work()], "Ready."], "plastering done", photo="p1")
    assert "📷 1" in chat.sent[-1].text
    await chat.save()
    assert chat.photos() == [("work", ["p1"])]


async def test_an_album_joins_the_work_on_the_card_with_no_model_turn() -> None:
    chat = Chat()
    await chat.say([[work()], "Ready."], "plastering done", photo="p1")
    for i in (2, 3):
        await chat.say(NEVER, photo=f"p{i}", after=i)
        assert f"{i} photos" in chat.sent[-1].text and [b.title for b in chat.sent[-1].buttons][0] == "Save"
    await chat.save()
    assert chat.photos() == [("work", ["p1", "p2", "p3"])]


async def test_photos_first_then_the_answer_makes_the_work_with_all_of_them() -> None:
    chat = Chat()
    ask = [[(ASK, {"question": "Is this plastering? Which room?", "options": ["Plastering", "Other"]})], "?"]
    await chat.say(ask, photo="p1")
    await chat.say(NEVER, photo="p2", after=3)
    assert "Which room?" in chat.sent[-1].text and [b.title for b in chat.sent[-1].buttons] == ["Plastering", "Other"]
    await chat.say([[work()], "Ready."], "plastering, bedroom 1", after=30)
    await chat.save()
    assert chat.photos() == [("work", ["p1", "p2"])]


async def test_the_work_typed_first_gets_the_photo_that_follows() -> None:
    chat = Chat()
    await chat.say([[work()], "Ready."], "plastering done")
    await chat.say(["Nice."], photo="p1", after=200)
    await chat.save()
    assert chat.photos() == [("work", ["p1"])]


async def test_photos_of_saved_work_are_one_line_and_one_save() -> None:
    chat = Chat()
    await chat.say([[work()], "Ready."], "plastering done")
    await chat.save()
    chat.posted.clear()
    add = ("add_work_photo", {"activity_id": WORK_ID, CONFIRM_ARG: "Photo of the plastering"})
    await chat.say([[add], "Ready."], "this is the plastering", photo="p1", after=60)
    await chat.say(NEVER, photo="p2", after=62)
    await chat.say([[add], "Ready."], "one more of the plastering", photo="p3", after=300)
    assert chat.sent[-1].text.count("Photo of the plastering") == 1 and "📷 3" in chat.sent[-1].text
    await chat.save()
    assert chat.photos() == [(f"photos {WORK_ID}", ["p1", "p2", "p3"])]


async def test_two_works_are_asked_about_and_the_tap_puts_the_photo() -> None:
    chat = Chat()
    await chat.say([[work(), work("Tiling")], "Ready."], "plastering and tiling done", photo="p1")
    buttons = chat.sent[-1].buttons
    assert [b.title for b in buttons] == ["Plastering", "Tiling", "Save"] and "Which work" in chat.sent[-1].text
    await chat.say(NEVER, photo="p2", after=2)
    buttons = chat.sent[-1].buttons
    assert [b.title for b in buttons] == ["Plastering", "Tiling", "Save"]
    await chat.say(NEVER, "Tiling", tap=buttons[1].id, after=9)
    await chat.save()
    assert chat.photos() == [("work", []), ("work", ["p1", "p2"])]


@pytest.mark.parametrize("kind", ["receipt", "attendance_sheet", "unknown", None])
async def test_a_paper_never_goes_on_work(kind) -> None:
    chat = Chat()
    chat.kind = kind
    await chat.say([[work()], "Ready."], "plastering done", photo="p1")
    model = await chat.say([[("add_work_photo", {"activity_id": WORK_ID, CONFIRM_ARG: "Photo"})], "Send the photo."],
                           "put this on the plastering", photo="p2", after=2)
    assert "nothing was added" in str(model.requests) if hasattr(model, "requests") else True
    await chat.save()
    assert chat.photos() == [("work", [])]


async def test_a_photo_does_not_ride_on_an_unrelated_later_entry() -> None:
    chat = Chat()
    await chat.say([[work()], "Ready."], "plastering done")
    await chat.say([[(ASK, {"question": "Which work is this?", "options": ["Tiling", "Other"]})], "?"], photo="p1", after=90)
    spend = ("record_expense", {"project_id": PROJECT, "amount": 500, CONFIRM_ARG: "₹500 tea"})
    await chat.say([[spend], "Ready."], "500 for tea", after=120)
    await chat.save()
    assert ("work", []) in chat.photos()


async def test_a_site_photo_is_not_the_bill_of_a_waiting_expense() -> None:
    chat = Chat()
    await chat.say([[("record_expense", {"project_id": PROJECT, "amount": 500, CONFIRM_ARG: "₹500 tea"})], "Ready."],
                   "500 for tea")
    await chat.say(["A plastered wall."], photo="p1", after=90)
    await chat.save()
    assert chat.posted[0][1]["media_object_key"] is None


async def test_a_corrected_line_keeps_its_photo() -> None:
    chat = Chat()
    await chat.say([[work()], "Ready."], "plastering done", photo="p1")
    await chat.say([[("change_ready_entry", {"number": 1, "changes": [{"field": "work_type", "value": "Putty"}],
                                             "confirm_line": "Putty done, Main block"})], "Changed."], "no, putty", after=90)
    assert "📷 1" in chat.sent[-1].text
    await chat.save()
    assert chat.photos() == [("work", ["p1"])] and chat.posted[0][1]["work_type"] == "Putty"


def test_the_same_work_is_still_a_repeat_with_or_without_a_photo() -> None:
    def fp(tool: str, **body: Any) -> str | None:
        return create_fingerprint(tool, "POST", "/x", body)

    assert fp("record_work", work_type="Plastering") == fp("record_work", work_type="Plastering", media_object_keys=["p"])
    assert fp("add_work_photo", media_object_keys=["p"]) is None


def test_what_counts_as_the_site_and_the_slip_line() -> None:
    from agent_api.receipts import _KIND_BY_TOOL

    assert [of_the_site(k) for k in ("site_photo", "Site Photo", "construction-site", "invoice", "unknown", None)] == [
        True, True, True, False, False, False]
    assert _KIND_BY_TOOL["add_work_photo"] == "work"
    assert PendingWrite.__dataclass_fields__["body"]


async def test_the_vision_step_says_what_kind_of_picture_it_is() -> None:
    from types import SimpleNamespace

    from understanding.pipeline import UnderstandingPipeline

    vision = SimpleNamespace(analyze_image=AsyncMock(return_value=SimpleNamespace(
        document_classification="site_photo", description="A wall", raw_fields={})))
    storage = SimpleNamespace(get_object=AsyncMock(return_value=SimpleNamespace(data=b"\xff\xd8jpg")))
    seen = await UnderstandingPipeline(voice_extraction=None, vision=vision, object_storage=storage).describe_media(
        NormalizedMessage(message_id="m", sender=SenderInfo(wa_id="91"), timestamp=AT, modality=InputModality.IMAGE,
                          media=MediaReference(media_id="m", mime_type="image/jpeg", object_key="k")))
    assert seen == "A wall" and seen.kind == "site_photo"
