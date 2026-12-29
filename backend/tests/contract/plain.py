"""An answer as text, for "this figure must never be in it" checks (29 Dec 2026).

A record's id is random hex and a time's microseconds are digits: about one run in some hundreds, one of them holds the
very figure a test forbids ("4200" in ``e8704200a99b``) and the test fails with nothing leaked. They are taken out
first; every name, amount and quantity stays."""

from __future__ import annotations

import json
import re
from typing import Any

_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
_FRACTION = re.compile(r"(?<=T\d\d:\d\d:\d\d)\.\d+")


def words_of(body: Any) -> str:
    return _FRACTION.sub("", _ID.sub("<id>", json.dumps(body)))
