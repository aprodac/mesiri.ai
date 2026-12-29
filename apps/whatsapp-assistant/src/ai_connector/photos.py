"""AIC-06: a photo or PDF for an entry, from ChatGPT (a file it was given) or from the dashboard. Kept small.

ChatGPT hands a tool a short-lived address of the file (``openai/fileParams``). Only its own file hosts are fetched,
over https, with no redirects: the address comes from outside, so it must never reach anything else.
"""

from __future__ import annotations

import io
from urllib.parse import urlsplit

import httpx

from mesiri.domains.expenses.bill_file import BILL_MAX_BYTES, decode_bill

FILE_HOSTS = (".oaiusercontent.com",)
FETCH_MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 60_000_000


def address_allowed(url: str) -> bool:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and port in (None, 443) and not parts.username and not parts.password
            and any(host.endswith(h) for h in FILE_HOSTS))


async def fetch(url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> bytes:
    if not address_allowed(url):
        raise ValueError("The photo can't be read from there. Add it on the entry's page in Mesiri.")
    data = bytearray()
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False, transport=transport) as http, \
                http.stream("GET", url) as response:
            if response.status_code != 200:
                raise ValueError("The photo could not be read. Send it again.")
            async for chunk in response.aiter_bytes():
                data += chunk
                if len(data) > FETCH_MAX_BYTES:
                    raise ValueError("The photo is too big: 15 MB at most.")
    except httpx.HTTPError as exc:
        raise ValueError("The photo could not be read. Send it again.") from exc
    return bytes(data)


def fit(data: bytes) -> tuple[bytes, str]:
    """The file as Mesiri keeps bills: a PDF as it is, a picture as a JPEG of 700 KB or less."""
    if data.startswith(b"%PDF-"):
        if len(data) > BILL_MAX_BYTES:
            raise ValueError("The PDF is too big: 700 KB at most.")
        return data, "application/pdf"
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as opened:
            if opened.width * opened.height > MAX_PIXELS:
                raise ValueError("The photo is too big.")
            picture = ImageOps.exif_transpose(opened).convert("RGB")
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Send a photo (JPEG, PNG or WebP) or a PDF.") from exc
    for side, quality in ((2000, 80), (1600, 70), (1200, 60), (900, 50)):
        small = picture.copy()
        small.thumbnail((side, side))
        out = io.BytesIO()
        small.save(out, "JPEG", quality=quality, optimize=True)
        if out.tell() <= BILL_MAX_BYTES:
            return out.getvalue(), "image/jpeg"
    raise ValueError("The photo is too big.")


def from_dashboard(data_base64: str, content_type: str) -> tuple[bytes, str]:
    data, _ext, kind = decode_bill(data_base64, content_type, what="photo")
    return data, kind
