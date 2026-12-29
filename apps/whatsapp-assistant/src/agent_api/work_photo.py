"""WA-317 (Ilan, 29 Dec 2026: "Build WhatsApp photos"): a site photo goes on the work it shows, on the same Save.

The code decides where a photo goes, as for bills (``bill_photo.py``); the model only prepares the work, or says which
saved work a photo belongs to (``add_work_photo``):

1. the photo's own message makes one piece of work: the photo is on it;
2. the photo comes first and Mesiri asks what or where: every photo sent meanwhile waits for the answer, and goes on the
   work the answer makes;
3. one piece of work is waiting on the card: the photo is on it, and the rest of the album joins it (no model turn);
4. the work is already saved: the model prepares ``add_work_photo`` on it, one line however many photos.

With two pieces of work it could be, the code asks with their names; it never guesses. Only a photo the vision step
read as the site goes on work: a client sees work photos once a day's report is approved, so a bill, an attendance
sheet or any other paper never does.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from .agent import PHOTOS_FIELD, WORK_PHOTO_TOOL, PendingWrite

WORK_TOOL = "record_work"
#: How long photos wait for the answer to the question they raised.
CARRY_S = 15 * 60
#: Photos sent this close together, with no words on the later ones, are one album.
ALBUM_S = 60
#: The API takes this many on one save.
MOST = 30
#: WhatsApp cuts a button's title here.
TITLE = 20
#: What the vision step calls a picture of the site itself (``mesiri_ai`` vision prompt: "site_photo").
SITE_KINDS = frozenset({"site_photo", "site_image", "construction_site", "construction_site_photo", "construction_photo",
                        "progress_photo", "site_progress_photo", "work_progress_photo"})
_MARK = re.compile(r" · 📷 \d+$")


def of_the_site(kind: str | None) -> bool:
    """True when the vision step read the picture as the site, not a paper, a screenshot or something unclear."""
    return re.sub(r"[\s-]+", "_", str(kind or "").strip().casefold()) in SITE_KINDS


def keys_on(entry: PendingWrite) -> list[str]:
    return [str(k) for k in entry.body.get(PHOTOS_FIELD) or []]


def with_photos(entry: PendingWrite, keys: Iterable[str]) -> PendingWrite:
    """The entry with these photos added, each once, and their number on its line ("Plastering · 📷 2")."""
    on = list(dict.fromkeys([*keys_on(entry), *keys]))[:MOST]
    if not on:
        return entry
    return replace(entry, body={**entry.body, PHOTOS_FIELD: on}, summary=f"{_MARK.sub('', entry.summary)} · 📷 {len(on)}")


def _put(pending: list[PendingWrite], entry_key: str, keys: Iterable[str]) -> list[PendingWrite]:
    return [with_photos(e, keys) if e.idempotency_key == entry_key else e for e in pending]


def _one_line_per_work(pending: list[PendingWrite]) -> list[PendingWrite]:
    """Photos added to the same saved work in several messages are one line on the card."""
    out: list[PendingWrite] = []
    for e in pending:
        i = next((i for i, o in enumerate(out) if e.tool == WORK_PHOTO_TOOL and o.tool == e.tool and o.path == e.path), None)
        if i is None:
            out.append(e)
        else:
            out[i] = with_photos(out[i], keys_on(e))
    return out


def carried(state: dict[str, Any], now: float) -> list[str]:
    """Case 2: the photos waiting for an answer, while fresh. Always taken off the state."""
    kept = state.pop("site_photos", None) or {}
    return [str(k) for k in kept.get("keys") or []] if now - float(kept.get("at") or 0) < CARRY_S else []


def _title(entry: PendingWrite) -> str:
    said = str(entry.body.get("work_type") or entry.body.get("narrative") or _MARK.sub("", entry.summary)).strip()
    return said if len(said) <= TITLE else said[:TITLE - 1].rstrip() + "…"


def _titles(works: list[PendingWrite]) -> dict[str, str]:
    """A button for each piece of work: its title -> its key; numbered when two read the same."""
    names = [_title(w) for w in works]
    if len({n.casefold() for n in names}) < len(names):
        names = [f"{i}. {n}"[:TITLE] for i, n in enumerate(names, 1)]
    return dict(zip(names, (w.idempotency_key for w in works), strict=True))


@dataclass(frozen=True)
class Placed:
    pending: list[PendingWrite]
    #: The photo is on a line of the card, so nothing else (an expense waiting for its bill) takes it.
    on_card: bool = False
    #: The buttons of "which work is this photo of?", when the code has to ask.
    ask: list[str] = field(default_factory=list)


def place(state: dict[str, Any], *, before: list[PendingWrite], after: list[PendingWrite], keys: list[str],
          sent_now: bool, asked: bool, sent_at: float, now: float) -> Placed:
    """Put ``keys`` on the work they belong to. ``before`` / ``after``: the card before and after this message.
    ``sent_now``: this message brought a photo of the site (else ``keys`` waited for this answer). ``asked``: the reply
    asks something. What is still open is kept in ``state``."""
    # A corrected line keeps its photos but its words are written anew: the number goes back on it.
    pending = [with_photos(e, []) if keys_on(e) else e for e in _one_line_per_work(after)]
    state.pop("album", None)
    if not keys:
        return Placed(pending)
    old = {e.idempotency_key for e in before}
    added = next((e for e in pending if e.tool == WORK_PHOTO_TOOL and set(keys) <= set(keys_on(e))), None)
    works = [e for e in pending if e.tool == WORK_TOOL]
    new = [e for e in works if e.idempotency_key not in old]
    nothing_new = all(e.idempotency_key in old for e in pending)
    could_be = new or ([] if asked or not (sent_now or nothing_new) else works)
    if added is not None:
        state["album"] = {"at": sent_at, "entry": added.idempotency_key}
        return Placed(pending, on_card=True)
    if len(could_be) == 1:
        entry = could_be[0].idempotency_key
        if sent_now:
            state["album"] = {"at": sent_at, "entry": entry}
        return Placed(_put(pending, entry, keys), on_card=True)
    if 2 <= len(could_be) <= 3 and not asked:
        choices = _titles(could_be)
        state["photo_which"] = {"keys": keys, "choices": choices, "at": now}
        if sent_now:
            state["album"] = {"at": sent_at, "entry": None}
        return Placed(pending, on_card=True, ask=list(choices))
    if asked:
        state["site_photos"] = {"keys": keys, "at": now}
        if sent_now:
            state["album"] = {"at": sent_at, "entry": None}
    return Placed(pending)


def answered(state: dict[str, Any], ready: list[PendingWrite], text: str, now: float) -> list[PendingWrite] | None:
    """The answer to "which work is this photo of?": the card with the photos on that work. None when this message does
    not name one; the photos then wait as in case 2."""
    open_ = state.pop("photo_which", None) or {}
    if not open_.get("keys") or now - float(open_.get("at") or 0) >= CARRY_S:
        return None
    said = text.strip().casefold()
    waiting = {e.idempotency_key for e in ready}
    named = [k for title, k in (open_.get("choices") or {}).items() if k in waiting and title.casefold() == said]
    if len(named) == 1:
        return _put(ready, named[0], open_["keys"])
    state["site_photos"] = {"keys": open_["keys"], "at": open_["at"]}
    return None


def album(state: dict[str, Any], ready: list[PendingWrite], key: str, sent_at: float, now: float
          ) -> tuple[list[PendingWrite], int] | None:
    """The next photo of an album whose first one is on the card, or raised a question still open: (the card, how many
    photos it has now), with no model turn. None when it is not one."""
    last = state.get("album") or {}
    if not last or abs(sent_at - float(last.get("at") or 0)) > ALBUM_S:
        return None
    if last.get("entry"):
        if not any(e.idempotency_key == last["entry"] for e in ready):
            return None  # saved or cancelled meanwhile
        out = _put(ready, last["entry"], [key])
        count = next(len(keys_on(e)) for e in out if e.idempotency_key == last["entry"])
    elif open_ := (state.get("photo_which") or state.get("site_photos")):
        if now - float(open_.get("at") or 0) >= CARRY_S:
            return None
        open_["keys"] = list(dict.fromkeys([*open_["keys"], key]))[:MOST]
        out, count = ready, len(open_["keys"])
    else:
        return None
    state["album"] = {**last, "at": sent_at}
    return out, count
