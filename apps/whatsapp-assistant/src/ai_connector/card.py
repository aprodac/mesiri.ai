"""AIC-06: the entry card an AI app draws (MCP Apps, ``ui://``; ChatGPT reads the same page).

One self-contained page: no network, no outside script, so it runs under the strictest rules a host sets. The host
hands it the tool's answer (``structuredContent``) and it draws each entry: a coloured state, what will be recorded,
the person's own words, what to look at twice, and a button to the entry in Mesiri. Text only goes in as text.
"""

from __future__ import annotations

from typing import Any

#: A host keeps the page by its address: change the number whenever the page changes.
URI = "ui://mesiri/entry-card-v1.html"
MIME = "text/html;profile=mcp-app"
TOOL_META: dict[str, Any] = {"ui": {"resourceUri": URI}, "openai/outputTemplate": URI}
_UI = {"ui": {"prefersBorder": False, "csp": {"connectDomains": [], "resourceDomains": []}}}
LISTING = {"uri": URI, "name": "Mesiri entry", "description": "An entry sent to Mesiri and its state", "mimeType": MIME,
           "_meta": _UI}


def contents() -> dict[str, Any]:
    return {"uri": URI, "mimeType": MIME, "text": PAGE, "_meta": _UI}


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mesiri entry</title>
<style>
:root{color-scheme:light;--bg:#fff;--ink:#14213d;--soft:#5b6780;--line:#dfe4ee;--tint:#f4f6fa;
--wait:#9a4a00;--waitbg:#fff1dc;--ok:#0b6b45;--okbg:#def5e9;--bad:#b3202c;--badbg:#fde7e8;--off:#5b6780;--offbg:#eceff5}
:root[data-theme=dark]{color-scheme:dark;--bg:#142039;--ink:#eef2fb;--soft:#a9b5cf;--line:#2b3a5c;--tint:#1b2947;
--wait:#ffc98a;--waitbg:#4a2d0c;--ok:#8ee5bb;--okbg:#0f4030;--bad:#ffb1b6;--badbg:#54202a;--off:#a9b5cf;--offbg:#26345400}
*{box-sizing:border-box}body{margin:0;padding:2px;background:transparent;color:var(--ink);
font:15px/1.45 var(--font-sans,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif)}
.card{background:var(--bg);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin-bottom:10px}
.state{display:flex;align-items:center;gap:8px;padding:9px 14px;font-weight:650}
.state svg{flex:none}.wait{color:var(--wait);background:var(--waitbg)}.ok{color:var(--ok);background:var(--okbg)}
.bad{color:var(--bad);background:var(--badbg)}.off{color:var(--off);background:var(--offbg)}
.in{padding:12px 14px}h2{margin:0;font-size:16px}.where{color:var(--soft);font-size:13px}
dl{margin:10px 0 0;display:grid;grid-template-columns:minmax(84px,34%) 1fr;gap:5px 12px}
dt{color:var(--soft)}dd{margin:0;font-weight:600;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.said{margin:12px 0 0;padding:8px 10px;background:var(--tint);border-radius:8px;overflow-wrap:anywhere}
.said b,.note b{display:block;font-size:12px;color:var(--soft);font-weight:600}
.flag{margin:8px 0 0;padding:7px 10px;border-radius:8px;color:var(--wait);background:var(--waitbg);font-size:14px}
.note{margin:12px 0 0;padding:8px 10px;border-radius:8px;color:var(--bad);background:var(--badbg)}.note b{color:inherit}
button{margin-top:12px;min-height:44px;padding:0 16px;border-radius:10px;border:1px solid var(--line);background:var(--bg);
color:var(--ink);font:inherit;font-weight:600;cursor:pointer}button:focus-visible{outline:3px solid #4c7dff;outline-offset:2px}
.small .in{padding:10px 14px}.empty{padding:14px;color:var(--soft)}
</style></head><body><main id="root" aria-live="polite"></main>
<script>
(function(){
"use strict";
var root=document.getElementById("root"),next=1,waiting={},host=window.parent;
var ICON={wait:"M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18",ok:"M20 6 9 17l-5-5",
bad:"M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3",off:"M6 6l12 12M18 6 6 18"};
function el(tag,cls,text){var n=document.createElement(tag);if(cls)n.className=cls;if(text!=null)n.textContent=text;return n}
function icon(tone){var ns="http://www.w3.org/2000/svg",s=document.createElementNS(ns,"svg"),p=document.createElementNS(ns,"path");
s.setAttribute("width","18");s.setAttribute("height","18");s.setAttribute("viewBox","0 0 24 24");s.setAttribute("fill","none");
s.setAttribute("stroke","currentColor");s.setAttribute("stroke-width","2.4");s.setAttribute("stroke-linecap","round");
s.setAttribute("stroke-linejoin","round");s.setAttribute("aria-hidden","true");p.setAttribute("d",ICON[tone]||ICON.off);
s.appendChild(p);return s}
function send(m){host.postMessage(m,"*")}
function ask(method,params){var id=next++;send({jsonrpc:"2.0",id:id,method:method,params:params});
return new Promise(function(ok,no){waiting[id]={ok:ok,no:no}})}
function open(url){if(!/^https:\/\//.test(url))return;
ask("ui/open-link",{url:url}).catch(function(){if(window.openai&&window.openai.openExternal)window.openai.openExternal({href:url})})}
function draw(data){
if(!data||!Array.isArray(data.entries))return;
root.textContent="";var many=data.entries.length>1;
if(!data.entries.length)root.appendChild(el("p","empty",data.note||"No entries yet."));
data.entries.forEach(function(e){
var tone=/^(wait|ok|bad|off)$/.test(e.tone)?e.tone:"off",c=el("section","card"+(many?" small":"")),st=el("div","state "+tone);
st.appendChild(icon(tone));st.appendChild(el("span","",e.status_words));c.appendChild(st);
var box=el("div","in");box.appendChild(el("h2","",e.title));
var where=[e.project,e.site].filter(Boolean).join(" \u00b7 ");if(where)box.appendChild(el("div","where",where));
var dl=el("dl");(e.lines||[]).slice(0,many?3:40).forEach(function(l){dl.appendChild(el("dt","",l.label));dl.appendChild(el("dd","",l.value))});
box.appendChild(dl);
if(e.said&&!many){var s=el("div","said");s.appendChild(el("b","","In your words"));s.appendChild(document.createTextNode(e.said));box.appendChild(s)}
if(!many)(e.flags||[]).forEach(function(f){box.appendChild(el("div","flag","Check: "+f))});
if(e.reason){var n=el("div","note");n.appendChild(el("b","","Sent back"+(e.decided_by?" by "+e.decided_by:"")));
n.appendChild(document.createTextNode(e.reason));box.appendChild(n)}
if(!many||e.reason){var b=el("button","",e.status==="pending"&&!e.has_photo?"Open or add a photo":"Open in Mesiri");
b.type="button";b.addEventListener("click",function(){open(e.url)});box.appendChild(b)}
c.appendChild(box);root.appendChild(c)});size()}
function size(){send({jsonrpc:"2.0",method:"ui/notifications/size-changed",
params:{width:document.documentElement.scrollWidth,height:Math.ceil(document.body.getBoundingClientRect().height)}})}
function look(ctx){if(!ctx)return;if(ctx.theme)document.documentElement.dataset.theme=ctx.theme;
var f=ctx.styles&&ctx.styles.variables&&ctx.styles.variables["--font-sans"];
if(f)document.documentElement.style.setProperty("--font-sans",f)}
window.addEventListener("message",function(ev){
if(ev.source!==host)return;var m=ev.data;if(!m||m.jsonrpc!=="2.0")return;
if(m.id!=null&&!m.method){var w=waiting[m.id];if(w){delete waiting[m.id];m.error?w.no(m.error):w.ok(m.result)}return}
if(m.method==="ui/notifications/tool-result")draw(m.params&&m.params.structuredContent);
else if(m.method==="ui/notifications/host-context-changed")look(m.params);
else if(m.method==="ui/resource-teardown"||m.method==="ping")send({jsonrpc:"2.0",id:m.id,result:{}})});
if(window.matchMedia&&matchMedia("(prefers-color-scheme:dark)").matches)document.documentElement.dataset.theme="dark";
ask("ui/initialize",{protocolVersion:"2026-01-26",appInfo:{name:"mesiri-entry",version:"1.0.0"},appCapabilities:{}})
.then(function(r){look(r&&r.hostContext);send({jsonrpc:"2.0",method:"ui/notifications/initialized",params:{}});size()})
.catch(function(){});
if(window.ResizeObserver)new ResizeObserver(size).observe(document.body);
if(window.openai){look({theme:window.openai.theme});draw(window.openai.toolOutput)}
window.addEventListener("openai:set_globals",function(ev){var g=ev.detail&&ev.detail.globals;if(g&&g.toolOutput)draw(g.toolOutput)});
})();
</script></body></html>
"""
