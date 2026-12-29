"""DOC-07: which site photos go in the handover pack, and in which folder."""

from __future__ import annotations

import datetime
import zipfile
from types import SimpleNamespace

from mesiri.domains.documents import handover


def _row(key: str, place: list[str], site: str = "Main", day: int = 1) -> dict:
    return {"media_object_key": key, "place": place, "site_id": site, "site_name": site, "work_type": "wall_putty",
            "day": datetime.date(2026, 12, day)}


def test_the_newest_of_a_room_go_in_and_the_rest_are_counted() -> None:
    n = handover.PHOTOS_PER_ROOM
    photos, more = handover.by_room([_row(f"k{i}", ["First Floor", "R2"]) for i in range(n + 3)] + [_row("k0", ["First Floor", "R2"])])
    assert ([p["key"] for p in photos], more) == ([f"k{i}" for i in range(n)], 3)


def test_the_same_room_name_on_two_sites_is_two_folders() -> None:
    photos, _ = handover.by_room([_row("a", ["Ground Floor"], "Villa A"), _row("b", ["Ground Floor"], "Villa B"),
                                  _row("c", [], "Villa A")])
    assert [(p["folder"], p["key"]) for p in photos] == [
        ("Villa A/Ground Floor", "a"), ("Villa B/Ground Floor", "b"), (f"Villa A/{handover.NO_ROOM}", "c")]


def test_a_place_name_cannot_leave_its_folder() -> None:
    photos, _ = handover.by_room([_row("a", ["..", "../../etc"])])
    assert ".." not in photos[0]["folder"].split("/") and len(photos[0]["folder"].split("/")) == 2


async def test_photos_stop_at_the_size_limit_and_the_pack_says_so(monkeypatch) -> None:
    monkeypatch.setattr(handover, "MAX_PACK_BYTES", 25)

    class Storage:
        async def get_object(self, key):
            return SimpleNamespace(data=b"x" * 10)

    photos, more = handover.by_room([_row(k, ["R1"]) for k in ("a.jpg", "b.jpg", "c.jpg")])
    out = await handover.build("P", {"documents": [], "cubes": [], "photos": photos, "more_photos": more}, Storage(), b"%PDF")
    pack = zipfile.ZipFile(out)
    names = [n for n in pack.namelist() if n.startswith(handover.PHOTO_FOLDER)]
    assert names == ["5 Site photos/R1/2026-12-01 Wall putty.jpg", "5 Site photos/R1/2026-12-01 Wall putty (2).jpg"]
    assert "1 more site photos" in pack.read("Not included.txt").decode()
