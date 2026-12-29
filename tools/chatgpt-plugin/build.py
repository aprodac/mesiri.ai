#!/usr/bin/env python3
"""AIC-04: make Mesiri's public pages and the ChatGPT plugin ZIP from one set of facts (publisher.json).

    python3 tools/chatgpt-plugin/build.py --draft OUT   # to read: blanks are shown in yellow; nothing is published
    python3 tools/chatgpt-plugin/build.py               # for real: refuses while any fact is missing

For real, it writes apps/dashboard/public/{privacy,terms,support}/index.html (live with the next deploy) and
tools/chatgpt-plugin/dist/mesiri-chatgpt-plugin.zip (upload it at platform.openai.com/plugins).
"""

from __future__ import annotations

import html
import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[1] / "apps" / "dashboard" / "public"
PAGES = {"privacy": "Privacy policy", "terms": "Terms of service", "support": "Help"}
#: Not needed for the pages, only for the ZIP: the video is recorded after the pages and the demo account exist.
ZIP_ONLY = {"demo_recording_url"}
HOLE = re.compile(r"\{\{(\w+)\}\}")

SHELL = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · Mesiri</title><link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style>
:root{{color-scheme:light dark;--bg:#fff;--ink:#1a1d21;--soft:#555c66;--line:#e2e5ea;--link:#1d4ed8}}
@media(prefers-color-scheme:dark){{:root{{--bg:#15181c;--ink:#eef0f3;--soft:#a8afba;--line:#2d323a;--link:#9dbcff}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);
font:17px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;border-top:6px solid #facc15}}
main,header,footer{{max-width:44rem;margin:0 auto;padding:0 1.25rem}}
header{{padding-top:1.5rem;display:flex;flex-wrap:wrap;gap:.25rem 1.25rem;align-items:center}}
header b{{font-size:1.25rem;margin-right:auto}}nav a,footer a{{display:inline-block;padding:.6rem .4rem}}
h1{{font-size:2rem;line-height:1.2;margin:2rem 0 .5rem}}h2{{font-size:1.25rem;line-height:1.3;margin:2rem 0 .5rem}}
.lead{{font-size:1.15rem;color:var(--soft)}}a{{color:var(--link);overflow-wrap:anywhere}}li{{margin:.4rem 0}}
footer{{border-top:1px solid var(--line);color:var(--soft);margin-top:3rem;padding-top:1rem;padding-bottom:3rem}}
mark{{background:#fde047;color:#1a1d21;padding:0 .3em}}.draft{{background:#fde047;color:#1a1d21;padding:.6rem 1.25rem;text-align:center}}
</style></head><body>{banner}
<header><b>Mesiri</b><nav><a href="/privacy/">Privacy</a> <a href="/terms/">Terms</a> <a href="/support/">Help</a></nav></header>
<main>{body}</main>
<footer><p>{dated}</p></footer></body></html>
"""


def facts() -> dict:
    return json.loads((HERE / "publisher.json").read_text("utf-8"))


def missing(f: dict, *, for_zip: bool) -> list[str]:
    out = [k for k, v in f.items() if isinstance(v, str) and not v.strip() and (for_zip or k not in ZIP_ONLY)]
    if f["service_providers_confirmed"] is not True:
        out.append("service_providers_confirmed (check the list, then set it to true)")
    return out


def page(name: str, f: dict, *, draft: bool) -> str:
    def fill(m: re.Match) -> str:
        key = m.group(1)
        if key == "service_providers":
            return "<ul>" + "".join(f"<li>{html.escape(a)}: {html.escape(b)};</li>" for a, b in f[key]) + "</ul>"
        value = str(f[key]).strip()
        if value:
            return html.escape(value)
        return f"[{key}]" if m.string[max(0, m.start() - 7):m.start()] == "mailto:" else f"<mark>{key.replace('_', ' ')}</mark>"

    body = HOLE.sub(fill, (HERE / "pages" / f"{name}.html").read_text("utf-8"))
    dated = f"In force from {f['effective_date'] or '(date)'}. {f['legal_name'] or '(company)'}"
    banner = '<div class="draft">Draft to check. Yellow words are still needed.</div>' if draft else ""
    return SHELL.format(title=PAGES[name], body=body, dated=html.escape(dated), banner=banner)


def write_pages(f: dict, out: Path, *, draft: bool) -> None:
    for name in PAGES:
        (out / name).mkdir(parents=True, exist_ok=True)
        (out / name / "index.html").write_text(page(name, f, draft=draft), "utf-8")


def manifest(f: dict) -> dict:
    def fill(value):
        if isinstance(value, dict):
            return {k: fill(v) for k, v in value.items()}
        if isinstance(value, list):
            return [fill(v) for v in value]
        return HOLE.sub(lambda m: str(f[m.group(1)]).strip(), value) if isinstance(value, str) else value

    return fill(json.loads((HERE / "package" / "plugin.json").read_text("utf-8")))


def write_zip(f: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("plugin.json", json.dumps(manifest(f), ensure_ascii=False, indent=2))
        z.write(HERE / "package" / "mcp.json", "mcp.json")
        z.write(HERE / "package" / "assets" / "icon.png", "assets/icon.png")


def main(args: list[str]) -> int:
    f = facts()
    if args[:1] == ["--draft"] and len(args) == 2:
        write_pages(f, Path(args[1]), draft=True)
        print("Draft pages in", args[1], "\nStill needed:", ", ".join(missing(f, for_zip=True)) or "nothing")
        return 0
    if args:
        print(__doc__)
        return 2
    if gaps := missing(f, for_zip=False):
        print("Nothing written. Fill in publisher.json first:\n- " + "\n- ".join(gaps))
        return 1
    write_pages(f, PUBLIC, draft=False)
    print("Pages written to", PUBLIC)
    if gaps := missing(f, for_zip=True):
        print("No ZIP yet. Still needed:\n- " + "\n- ".join(gaps))
        return 0
    write_zip(f, HERE / "dist" / "mesiri-chatgpt-plugin.zip")
    print("ZIP written to", HERE / "dist")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
