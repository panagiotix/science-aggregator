"""Static website: daily digest pages, archive, statistics, RSS feed, JSON/CSV exports."""

from __future__ import annotations

import csv
import json
import shutil
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
from xml.sax.saxutils import escape as xesc

from .util import domain, parse_date

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

KIND_LABEL = {"news": "News", "paper": "Greek research", "social": "Bluesky"}


def _tz(cfg):
    name = cfg.get("site", {}).get("timezone", "Europe/Athens")
    return ZoneInfo(name) if ZoneInfo else None


def _fmt_dt(value: str | None, tz) -> str:
    dt = parse_date(value)
    if not dt:
        return ""
    if tz and (len(value or "") > 10):
        dt = dt.astimezone(tz)
        return dt.strftime("%d %b %Y, %H:%M")
    return dt.strftime("%d %b %Y")


def _badge(text, cls=""):
    return f'<span class="badge {cls}">{escape(str(text))}</span>'


def _metrics_html(it: dict) -> str:
    m = it.get("metrics") or {}
    out = []
    if m.get("outlets", 1) > 1:
        out.append(_badge(f'covered by {m["outlets"]} outlets', "hot"))
    if m.get("hn_points") or m.get("hn_comments"):
        link = m.get("hn_url", "#")
        out.append(f'<a class="metric" href="{escape(link)}" title="Hacker News">'
                   f'HN ▲{m.get("hn_points", 0)} · 💬{m.get("hn_comments", 0)}</a>')
    if m.get("bsky_posts"):
        out.append(f'<span class="metric" title="Bluesky posts linking here (7 days)">'
                   f'🦋 {m["bsky_posts"]} posts · ♥{m.get("bsky_likes", 0)} · '
                   f'⟲{m.get("bsky_reposts", 0)}</span>')
    if it["kind"] == "social":
        out.append(f'<span class="metric">♥{m.get("likes", 0)} · ⟲{m.get("reposts", 0)} · '
                   f'💬{m.get("replies", 0)}</span>')
    if m.get("news_mentions"):
        out.append(_badge(f'in the news ×{m["news_mentions"]}', "hot"))
    if m.get("researcher_shares"):
        out.append(_badge(f'shared by accounts you follow ×{m["researcher_shares"]}', "hot"))
    return " ".join(out)


def _card(it: dict, tz) -> str:
    kind = it["kind"]
    p = it.get("paper") or {}
    m = it.get("metrics") or {}
    badges = []
    if kind == "paper":
        if p.get("greek_first"):
            badges.append(_badge("Greek first author", "gr"))
        if p.get("greek_corresponding"):
            badges.append(_badge("Greek corresponding author", "gr"))
        if p.get("greek_last"):
            badges.append(_badge("Greek last author", "gr"))
        if p.get("type") == "preprint" or "preprint" in it.get("tags", []):
            badges.append(_badge("preprint", "warn"))
        if p.get("open_access"):
            badges.append(_badge("open access", "ok"))
        if p.get("n_authors"):
            badges.append(_badge(f'{p["n_authors"]} authors'))
        if p.get("cited_by"):
            badges.append(_badge(f'cited {p["cited_by"]}×'))
    if kind == "news" and it.get("doi_info"):
        di = it["doi_info"]
        label = f'paper: {di.get("venue") or di.get("doi")}'
        badges.append(f'<a class="badge" href="https://doi.org/{escape(di.get("doi", ""))}">'
                      f'{escape(label[:80])}</a>')
        if di.get("greek"):
            badges.append(_badge("Greek authors on cited paper", "gr"))
    elif kind == "news" and it.get("dois"):
        badges.append(f'<a class="badge" href="https://doi.org/{escape(it["dois"][0])}">'
                      f'DOI</a>')

    meta = [f'<span class="src">{escape(it["source"])}</span>']
    if it.get("lang") and it["lang"] != "en":
        meta.append(f'<span class="lang">{escape(it["lang"].upper())}</span>')
    if kind == "paper" and p.get("venue"):
        meta.append(f'<span class="venue">{escape(p["venue"])}</span>')
    when = _fmt_dt(it.get("published"), tz)
    if when:
        meta.append(f'<time datetime="{escape(it.get("published") or "")}">{when}</time>')
    if it.get("section"):
        meta.append(f'<span>{escape(it["section"])}</span>')
    if it.get("authors") and kind != "social":
        meta.append(f'<span class="authors">{escape(", ".join(it["authors"][:5]))}</span>')

    extra = ""
    if kind == "paper" and p.get("greek_institutions"):
        extra += ('<p class="inst">🇬🇷 ' + escape(" · ".join(p["greek_institutions"][:4]))
                  + "</p>")
    if kind == "paper" and p.get("oa_url"):
        extra += f'<p class="small"><a href="{escape(p["oa_url"])}">Free full text</a></p>'
    if kind == "social" and it.get("linked_url"):
        lt = it.get("linked_title") or domain(it["linked_url"])
        extra += (f'<p class="small">↗ <a href="{escape(it["linked_url"])}">'
                  f'{escape(lt)}</a></p>')
    if it.get("tags"):
        extra += '<p class="tags">' + " ".join(
            f"<span>{escape(t)}</span>" for t in it["tags"][:5]) + "</p>"

    if it.get("also"):
        extra += ('<details class="also"><summary>Also covered by '
                  + escape(", ".join(sorted({a["source"] for a in it["also"]})))
                  + "</summary><ul>" + "".join(
                      f'<li><a href="{escape(a["url"])}">{escape(a["title"])}</a> — '
                      f'{escape(a["source"])}</li>' for a in it["also"]) + "</ul></details>")

    summary = it.get("summary") or ""
    if kind == "social":
        title_html = f'<a href="{escape(it["url"])}">{escape(summary[:280])}</a>'
        summary = ""
    else:
        title_html = f'<a href="{escape(it["url"])}">{escape(it["title"])}</a>'

    ref = {
        "id": it["id"], "kind": kind, "url": it["url"], "source": it["source"],
        "title": it["title"] if kind != "social" else (it.get("summary") or "")[:200],
        "published": it.get("published") or it.get("_day") or "",
        "doi": (it.get("dois") or [""])[0] or (it.get("doi_info") or {}).get("doi", ""),
        "venue": p.get("venue") or (it.get("doi_info") or {}).get("venue", ""),
        "authors": [a for a in it.get("authors", []) if a != "et al."][:6],
        "summary": (it.get("summary") or "")[:300], "lang": it.get("lang") or "",
    }
    search_blob = " ".join([it["title"], it.get("summary", ""), it["source"],
                            " ".join(it.get("authors", [])),
                            " ".join(p.get("greek_institutions", []))]).lower()
    return f"""
<article class="card {kind}" data-kind="{kind}" data-source="{escape(it['source'])}"
  data-lang="{escape(it.get('lang') or '')}" data-day="{escape(it.get('_day') or '')}"
  data-date="{escape(it.get('published') or '')}" data-buzz="{m.get('buzz', 0)}"
  data-text="{escape(search_blob)}" data-id="{it['id']}"
  data-ref="{escape(json.dumps(ref, ensure_ascii=False))}">
  <button class="bm" title="Save for later" aria-label="Save for later">☆</button>
  <button class="st" title="Start a story from this item" aria-label="Start a story">📁</button>
  <span class="newmark">new</span><h3>{title_html}</h3>
  <p class="meta">{' · '.join(meta)}</p>
  {f'<p class="summary">{escape(summary)}</p>' if summary else ''}
  {extra}
  <p class="badges">{' '.join(badges)} {_metrics_html(it)}</p>
</article>"""


CSS = """
:root{--ink:#1b1b1b;--muted:#666;--line:#e4e1da;--bg:#faf9f6;--card:#fff;--accent:#0d5eaf;
--gr:#0d5eaf;--hot:#b4372b;--ok:#2d7a3e;--warn:#9a6a00}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;
color:var(--ink);background:var(--bg)}
header{border-bottom:3px double var(--ink);background:#fff;padding:18px 24px 10px}
header h1{font-family:Georgia,serif;margin:0;font-size:30px}
header .sub{color:var(--muted);margin:2px 0 8px}
nav a{margin-right:16px;color:var(--ink);font-weight:600;text-decoration:none}
nav a:hover{color:var(--accent)}
main{max-width:1180px;margin:0 auto;padding:16px 24px 60px}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0 16px;
position:sticky;top:0;background:var(--bg);padding:8px 0;z-index:2}
.controls input,.controls select{padding:7px 10px;border:1px solid var(--line);border-radius:6px;
font:inherit;background:#fff}.controls input{flex:1;min-width:200px}
.tabs button{border:1px solid var(--line);background:#fff;padding:6px 12px;border-radius:20px;
cursor:pointer;font:inherit}.tabs button.on{background:var(--ink);color:#fff;border-color:var(--ink)}
.count{color:var(--muted);font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.card.paper{border-left:4px solid var(--gr)}.card.social{border-left:4px solid #4a9eda}
.card h3{font-family:Georgia,serif;font-size:17px;margin:0 0 6px;line-height:1.3}
.card h3 a{color:var(--ink);text-decoration:none}.card h3 a:hover{color:var(--accent)}
.card.social h3{font-family:inherit;font-size:15px;font-weight:500}
.meta{color:var(--muted);font-size:13px;margin:0 0 6px}.src{font-weight:700;color:var(--ink)}
.lang{font-size:11px;border:1px solid var(--line);border-radius:3px;padding:0 4px}
.summary{margin:6px 0;font-size:14px}.small,.inst{font-size:13px;margin:4px 0}
.inst{color:var(--gr)}
.tags span{display:inline-block;font-size:11px;color:var(--muted);border:1px solid var(--line);
border-radius:3px;padding:0 5px;margin:0 3px 3px 0}
.badges{margin:8px 0 0;font-size:12px}
.badge{display:inline-block;padding:1px 7px;border-radius:10px;background:#f0eee8;
margin:0 4px 4px 0;color:var(--ink);text-decoration:none}
.badge.gr{background:#e3eefa;color:var(--gr)}.badge.hot{background:#fbe6e3;color:var(--hot)}
.badge.ok{background:#e4f3e7;color:var(--ok)}.badge.warn{background:#fbf1d9;color:var(--warn)}
.metric{display:inline-block;margin-right:8px;color:var(--muted);text-decoration:none}
h2{font-family:Georgia,serif;border-bottom:1px solid var(--line);padding-bottom:4px;margin-top:32px}
.statgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.stat{background:#fff;border:1px solid var(--line);border-radius:8px;padding:10px 14px}
.stat b{display:block;font-size:26px;font-family:Georgia,serif}
table{border-collapse:collapse;width:100%;background:#fff}td,th{padding:6px 10px;
border-bottom:1px solid var(--line);text-align:left;font-size:14px}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.bar{background:var(--accent);height:10px;border-radius:2px;display:inline-block}
.errors{background:#fff6e5;border:1px solid #f0d9a8;padding:8px 14px;border-radius:6px;
font-size:13px}.errors summary{cursor:pointer}
.also{font-size:13px;margin:6px 0}.also summary{cursor:pointer;color:var(--hot)}
.also ul{margin:4px 0 0 18px;padding:0}
.newmark{display:none;float:right;font-size:11px;background:var(--hot);color:#fff;
border-radius:3px;padding:0 5px;margin-left:6px}.card.isnew .newmark{display:inline-block}
.top{background:#fff;border:1px solid var(--line);border-radius:8px;padding:4px 16px}
.top ol{margin:8px 0;padding-left:22px}.top li{margin:10px 0}
.top li a.t{font-family:Georgia,serif;font-size:16px;color:var(--ink);text-decoration:none}
.top li a.t:hover{color:var(--accent)}.top .why{color:var(--muted);font-size:13px}
.how{font-size:13px;color:var(--muted);margin:6px 0 10px}.how summary{cursor:pointer}
#more{display:block;margin:18px auto;padding:8px 18px;border:1px solid var(--line);
background:#fff;border-radius:20px;font:inherit;cursor:pointer}
.card{position:relative}.card h3{padding-right:56px}
.st{position:absolute;top:9px;right:36px;border:0;background:none;font-size:17px;line-height:1;
cursor:pointer;opacity:.45;padding:2px}.st:hover{opacity:1}.card .newmark{margin-right:52px}
.bm{position:absolute;top:8px;right:8px;border:0;background:none;font-size:22px;line-height:1;
cursor:pointer;color:#b9b4a8;padding:2px}.bm:hover{color:var(--warn)}
.bm.on{color:#e0a100}
nav a.agenda b{background:var(--hot);color:#fff;border-radius:9px;padding:0 6px;font-size:12px;
margin-left:4px}
nav a.saved b{background:#e0a100;color:#fff;border-radius:9px;padding:0 6px;font-size:12px;
margin-left:4px}
.saved-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0 18px}
.saved-tools button,.saved-tools label{border:1px solid var(--line);background:#fff;
padding:6px 12px;border-radius:6px;font:inherit;cursor:pointer}
.saved-tools input[type=search]{flex:1;min-width:200px;padding:7px 10px;
border:1px solid var(--line);border-radius:6px;font:inherit}
.sv{background:#fff;border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:0 0 10px}
.sv h3{font-family:Georgia,serif;font-size:17px;margin:0 0 4px}.sv h3 a{color:var(--ink)}
.sv textarea{width:100%;min-height:38px;margin-top:6px;border:1px solid var(--line);
border-radius:6px;padding:6px 8px;font:inherit;font-size:14px;resize:vertical}
.sv .row{display:flex;justify-content:space-between;gap:10px;align-items:baseline}
.sv .rm{border:0;background:none;color:var(--muted);cursor:pointer;font:inherit;font-size:13px}
.sv .rm:hover{color:var(--hot)}.note-hint{color:var(--muted);font-size:13px}
nav a.refresh{float:right;margin-right:0;font-weight:600;color:var(--accent)}
nav a.refresh.spin{color:var(--muted)}
.rf-dlg{max-width:560px;width:calc(100% - 32px);border:1px solid var(--line);border-radius:10px;
padding:18px 22px;font:inherit;color:var(--ink);background:#fff;position:relative}
.rf-dlg::backdrop{background:rgba(0,0,0,.35)}.rf-dlg h3{font-family:Georgia,serif;margin:0 0 10px}
.rf-dlg ol{padding-left:20px;font-size:14px}.rf-dlg li{margin:4px 0}
.rf-dlg input{width:70%;padding:7px 9px;border:1px solid var(--line);border-radius:6px;font:inherit}
.rf-main{display:inline-block;background:var(--ink);color:#fff!important;border:0;border-radius:6px;
padding:8px 14px;font:inherit;font-weight:600;text-decoration:none;cursor:pointer}
.rf-x{position:absolute;top:8px;right:10px;border:0;background:none;font-size:22px;cursor:pointer;color:var(--muted)}
.rf-status{font-size:17px}.rf-warn{background:#fbe6e3;color:var(--hot);padding:8px 10px;border-radius:6px}
.rf-dlg summary{cursor:pointer;margin:8px 0}
footer{color:var(--muted);font-size:12px;text-align:center;padding:30px}
@media (max-width:600px){header h1{font-size:22px}.grid{grid-template-columns:1fr}}
"""

BM_JS = """
// Ask the browser to keep this site's data even when the disk gets full (asked once,
// at the first save, so Firefox's permission prompt appears only when it makes sense).
function keepData(){try{if(!navigator.storage||!navigator.storage.persist)return;
 navigator.storage.persisted().then(p=>{if(!p)navigator.storage.persist();});}catch(e){}}
const BM={k:'bookmarks',get(){try{return JSON.parse(localStorage.getItem(this.k)||'{}')}
 catch(e){return {}}},set(o){try{localStorage.setItem(this.k,JSON.stringify(o));keepData();return true}
 catch(e){alert('Could not save: this browser blocks local storage.');return false}},
 count(){return Object.keys(this.get()).length}};
function bmBadge(){const n=BM.count();document.querySelectorAll('nav a.saved b')
 .forEach(b=>{b.textContent=n;b.style.display=n?'':'none'});}
document.querySelectorAll('.card .bm').forEach(btn=>{const c=btn.closest('.card');
 const id=c.dataset.id;const paint=()=>{const on=!!BM.get()[id];btn.classList.toggle('on',on);
  btn.textContent=on?'★':'☆';btn.title=on?'Saved – click to remove':'Save for later';};paint();
 btn.onclick=e=>{e.preventDefault();const all=BM.get();
  if(all[id])delete all[id];else{const r=JSON.parse(c.dataset.ref);r.saved=new Date().toISOString();
   r.note='';all[id]=r;}
  if(BM.set(all)){paint();bmBadge();}};});
bmBadge();
// 2) Links to other sites always open in a new tab (also for content added later).
document.addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('a[href]');
 if(a&&a.host&&a.host!==location.host){a.target='_blank';a.rel='noopener noreferrer';}},true);
const ST={k:'stories',get(){try{return JSON.parse(localStorage.getItem(this.k)||'{}')}catch(e){return {}}},
 set(o){try{localStorage.setItem(this.k,JSON.stringify(o));keepData();return true}
 catch(e){alert('Could not save the story: browser storage is full or blocked.');return false}}};
function uid(p){return p+Date.now().toString(36)+Math.random().toString(36).slice(2,7)}
function storyFromRef(r){const all=ST.get();const now=new Date().toISOString();
 let s=Object.values(all).find(x=>x.articleId===r.id);
 if(!s){s={id:uid('s'),title:(r.title||'Untitled').slice(0,180),status:'ongoing',created:now,
  updated:now,notes:'',todos:[],articleId:r.id,docs:[{id:uid('d'),type:'article',title:r.title,
  url:r.url,ref:r,added:now}]};all[s.id]=s;if(!ST.set(all))return;}
 window.open((document.body.dataset.root||'')+'stories.html#'+s.id,'_blank');}
// Agenda: dates are compared in local time (YYYY-MM-DD strings).
const localDay=(d=new Date())=>new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,10);
const daysUntil=iso=>Math.round((new Date(iso+'T00:00:00')-new Date(localDay()+'T00:00:00'))/86400000);
function agendaBadge(){let n=0;for(const s of Object.values(ST.get())){if(s.status==='done')continue;
 if(s.deadline&&daysUntil(s.deadline)<=0)n++;for(const t of s.todos||[])if(!t.done&&t.due&&daysUntil(t.due)<=0)n++;}
 document.querySelectorAll('nav a.agenda b').forEach(b=>{b.textContent=n;b.style.display=n?'':'none';
  b.title=n+' due today or overdue';});}
agendaBadge();window.addEventListener('storage',e=>{if(e.key==='stories')agendaBadge();});
document.querySelectorAll('.card .st').forEach(btn=>{btn.onclick=e=>{e.preventDefault();
 storyFromRef(JSON.parse(btn.closest('.card').dataset.ref));};});
"""

JS = """
const $=id=>document.getElementById(id);
const cards=[...document.querySelectorAll('#grid .card')];const grid=$('grid');
const LATEST=document.body.dataset.latest||'';let kind='news',limit=150;
let lastVisit='';try{lastVisit=localStorage.getItem('lastVisit')||'';
 if(LATEST)localStorage.setItem('lastVisit',LATEST);}catch(e){}
if(lastVisit&&$('period')&&LATEST>lastVisit){const o=document.createElement('option');
 o.value='new';o.textContent='New since my last visit ('+lastVisit+')';$('period').prepend(o);}
const dayMs=86400000,latestT=LATEST?Date.parse(LATEST):0;
cards.forEach(c=>{if(lastVisit&&c.dataset.day>lastVisit)c.classList.add('isnew');});
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{
 document.querySelectorAll('.tabs button').forEach(x=>x.classList.remove('on'));
 b.classList.add('on');kind=b.dataset.k;limit=150;apply();});
function inPeriod(c){const p=$('period')?$('period').value:'all';if(p==='all')return true;
 if(p==='new')return c.classList.contains('isnew');
 const age=(latestT-Date.parse(c.dataset.day||LATEST))/dayMs;return age<+p;}
function apply(){const t=($('q').value||'').toLowerCase(),s=$('src').value,l=$('lang').value;
 const by=$('sort').value;let n=0,shown=0;
 const sorted=[...cards].sort((a,b)=>by==='buzz'?(+b.dataset.buzz)-(+a.dataset.buzz)
  :((b.dataset.date||b.dataset.day)||'').localeCompare((a.dataset.date||a.dataset.day)||''));
 sorted.forEach(c=>{grid.appendChild(c);const ok=(kind==='all'||c.dataset.kind===kind)&&
  (!s||c.dataset.source===s)&&(!l||c.dataset.lang===l)&&inPeriod(c)&&
  (!t||c.dataset.text.includes(t));if(ok)n++;const vis=ok&&shown<limit;if(vis)shown++;
  c.style.display=vis?'':'none';});
 $('cnt').textContent=n+' items';$('more').style.display=n>shown?'':'none';
 $('more').textContent='Show more ('+(n-shown)+' left)';}
$('more').onclick=()=>{limit+=150;apply();};
['q','src','lang','sort','period'].forEach(id=>$(id)&&$(id).addEventListener('input',()=>{limit=150;apply();}));
apply();
"""


def _page(cfg, title, body, depth=0, script=True, latest="", head="", tail="") -> str:
    site = cfg.get("site", {})
    up = "../" * depth
    return f"""<!doctype html><html lang="{escape(site.get('lang', 'en'))}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>{CSS}</style>
<link rel="alternate" type="application/rss+xml" href="{up}feed.xml" title="RSS">
<link rel="icon" type="image/png" sizes="32x32" href="{up}favicon-32.png">
<link rel="icon" type="image/png" sizes="16x16" href="{up}favicon-16.png">
<link rel="icon" type="image/png" sizes="192x192" href="{up}icon-192.png">
<link rel="apple-touch-icon" href="{up}apple-touch-icon.png">{head}</head>
<body data-latest="{escape(latest)}" data-root="{up}" data-repo="{escape(site.get('repo', ''))}">
<header><h1>{escape(site.get('title', 'Science Digest'))}</h1>
<p class="sub">{escape(site.get('subtitle', ''))}</p>
<nav><a href="{up}index.html">Latest</a><a href="{up}archive.html">Archive</a>
<a href="{up}saved.html" class="saved">★ Saved<b style="display:none"></b></a>
<a href="{up}stories.html">📁 Stories</a>
<a href="{up}agenda.html" class="agenda">📅 Agenda<b style="display:none"></b></a>
<a href="{up}stats.html">Statistics</a><a href="{up}feed.xml">RSS</a>
<a href="#" id="refresh" class="refresh" title="Collect the latest items now">⟳ Update now</a></nav></header>
<main>{body}</main>
<footer>Updated automatically every day · data in <code>data/</code> ·
metadata and links only; read the full stories at their sources.</footer>
<script>{BM_JS}</script>{f'<script>{JS}</script>' if script is True else
                          (f'<script>{script}</script>' if script else '')}{tail}
<script src="{up}refresh.js"></script></body></html>"""


AGENDA_BODY = """<h2 style="margin-top:8px">📅 Agenda</h2>
<p id="ag-summary" class="ag-summary"></p>
<div class="ag-add"><b>Add a task</b>
 <input id="ag-text" type="text" placeholder="What needs doing?">
 <select id="ag-story"></select><input id="ag-due" type="date"><button id="ag-addbtn">Add</button></div>
<div id="agenda"></div>
<p class="hint">Tasks and deadlines come from your ongoing stories in the 📁 Stories tab
(stored in this browser). Tick a task here to mark it done.</p>"""

CLIP_BODY = """<div id="clip">
<h2 style="margin-top:4px">📁 Add to a story</h2>
<label class="lbl">Title<input id="c-title" type="text"></label>
<p class="meta"><span id="c-site" class="src"></span> · <a id="c-url" target="_blank" rel="noopener noreferrer"></a></p>
<div id="c-sel-box" hidden><label class="chk"><input id="c-sel-on" type="checkbox" checked>
 Also add the text you selected, as a quote:</label><blockquote id="c-sel"></blockquote></div>
<label class="lbl">Story<select id="c-story"></select></label>
<div id="c-new-box" hidden><label class="lbl">Title of the new story<input id="c-new" type="text"></label></div>
<label class="chk"><input id="c-save" type="checkbox"> Also add to ★ Saved</label>
<p class="actions"><button id="c-add" class="btn-main">Add</button>
 <button id="c-cancel" class="btn">Cancel</button></p>
</div>"""

CLIP_CSS = """<style>header,footer{display:none}main{max-width:560px;padding:14px 20px}
.lbl{display:block;font-size:13px;color:var(--muted);margin:12px 0 0}
.lbl input,.lbl select{display:block;width:100%;margin-top:4px;padding:8px 10px;font:inherit;
 font-size:15px;color:var(--ink);border:1px solid var(--line);border-radius:6px;background:#fff}
#c-url{word-break:break-all;color:var(--muted)}.chk{display:block;margin:12px 0 0;font-size:14px}
blockquote{margin:6px 0 0;padding:8px 12px;border-left:3px solid var(--accent);background:#fff;
 font-size:14px;max-height:160px;overflow:auto;white-space:pre-wrap}
.actions{margin-top:18px;display:flex;gap:8px}.btn-main{flex:1;padding:10px;border:0;border-radius:6px;
 background:var(--ink);color:#fff;font:inherit;font-weight:600;cursor:pointer}
.done-box{text-align:center;padding:40px 10px}.done-box .big{font-size:20px;font-family:Georgia,serif}
.done-box .btn{cursor:pointer;font:inherit;margin:0 4px}</style>"""

STORIES_BODY = """<h2 style="margin-top:8px">Story manager</h2>
<details class="gn" open><summary>📝 General notes</summary>
<textarea id="gnotes" placeholder="Ideas, contacts, pitches for the editor… (saved automatically)"></textarea>
</details>
<details class="gn" id="bm-help"><summary>➕ Add pages from any website to a story</summary>
<p>Drag this button to your browser's <b>bookmarks bar</b> (show it with Ctrl+Shift+B):
 <a id="bm-link" class="bm-link" href="#" title="Drag me to the bookmarks bar">📁 Story</a></p>
<p class="hint">Then, on any article, click “📁 Story” in the bookmarks bar: a small window lets
you pick the story (or create one). If you select text on the page first, it is added as a
quote. Pop-ups must be allowed for this site. It does not work on Chrome's built-in PDF viewer
or on browser pages (settings, new tab).</p>
</details>
<div class="sm">
 <aside class="side">
  <button class="btn-main" id="new-story">＋ New story</button>
  <input id="sq" type="search" placeholder="Search stories…">
  <div class="sfilter"><button data-f="ongoing">Ongoing <b id="cnt-ongoing">0</b></button>
   <button data-f="done">Done <b id="cnt-done">0</b></button>
   <button data-f="all">All <b id="cnt-all">0</b></button></div>
  <ul id="slist"></ul>
  <div class="side-foot"><button id="backup" title="Download all stories, files, notes and saved items">Backup</button>
   <label title="Load a backup file">Restore<input id="restore" type="file" accept=".json" hidden></label></div>
  <p class="hint">Stored in this browser only. Use Backup/Restore to move to another device.</p>
  <div id="storage" class="hint"></div>
 </aside>
 <section>
  <div id="placeholder">Select a story on the left, create a new one, or click 📁 on any
   article in the digest to start a story from it.</div>
  <div id="editor" hidden>
   <div class="ed-head"><input id="stitle" aria-label="Story title">
    <button id="sstatus" class="status"></button><button id="sdelete">Delete story</button></div>
   <div class="ed-meta deadline"><label>⏰ Deadline <input id="sdeadline" type="date"></label>
    <span id="sdue"></span><span>· <span id="screated"></span> · <span id="saved-at"></span></span></div>

   <div class="panel" id="docs-panel"><h3>Documentation <small>drop files here</small></h3>
    <div class="add-row">
     <input id="link-url" type="url" placeholder="Paste a link (article, paper, dataset…)">
     <input id="link-title" type="text" placeholder="Title (optional)">
     <button id="link-add">Add link</button>
     <button id="text-add">Add text</button>
     <label>Add file…<input id="file-in" type="file" multiple hidden></label>
     <select id="from-saved"></select>
    </div>
    <div class="docs-split"><ul id="docs"></ul><div id="preview"></div></div>
   </div>

   <div class="two">
    <div class="panel"><h3>Notes</h3>
     <textarea id="snotes" placeholder="Angle, quotes, questions, sources to contact…"></textarea></div>
    <div class="panel"><h3>To do <small id="todo-count"></small></h3>
     <div class="add-row"><input id="todo-in" type="text" placeholder="e.g. Call the first author"
       style="flex:1"><input id="todo-due" type="date" title="Deadline (optional)">
       <button id="todo-add">Add</button></div>
     <ul id="todos"></ul></div>
   </div>
  </div>
 </section>
</div>"""

SAVED_BODY = """<h2 style="margin-top:8px">Saved for later</h2>
<p class="note-hint">Click ☆ on any item to keep it here, with a note if you like.
Saved items stay even after they leave the main page. They are stored in <b>this
browser</b> only: use “Backup” and “Restore” to move them to another device, and keep a
backup if you clear your browser data.</p>
<div class="saved-tools"><input id="sq" type="search" placeholder="Filter saved items…">
<button id="x-ris" title="For Zotero, Mendeley, EndNote">Export RIS (Zotero)</button>
<button id="x-csv">Export CSV</button><button id="x-md">Copy as list</button>
<button id="x-json">Backup</button>
<label>Restore<input id="imp" type="file" accept=".json" hidden></label>
<span class="count" id="scnt"></span></div><div id="slist"></div>"""

SAVED_JS = r"""
const $=id=>document.getElementById(id);
const esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function items(){return Object.entries(BM.get()).map(([id,r])=>({id,...r}))
 .sort((a,b)=>(b.saved||'').localeCompare(a.saved||''));}
function render(){const t=($('sq').value||'').toLowerCase();const all=items();
 const list=all.filter(r=>!t||[r.title,r.source,r.note,r.summary,(r.authors||[]).join(' ')]
  .join(' ').toLowerCase().includes(t));
 $('scnt').textContent=all.length+' saved';
 $('slist').innerHTML=list.length?list.map(r=>`<div class="sv" data-id="${esc(r.id)}">
  <div class="row"><h3><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a></h3>
  <span><button class="rm story">📁 Story</button> <button class="rm">Remove</button></span></div>
  <p class="meta"><span class="src">${esc(r.source)}</span>${r.venue?' · '+esc(r.venue):''}
  · ${esc((r.published||'').slice(0,10))}${r.doi?` · <a href="https://doi.org/${esc(r.doi)}">doi:${esc(r.doi)}</a>`:''}
  · saved ${esc((r.saved||'').slice(0,10))}</p>
  ${r.authors&&r.authors.length?`<p class="small">${esc(r.authors.join(', '))}</p>`:''}
  ${r.summary?`<p class="summary">${esc(r.summary)}</p>`:''}
  <textarea placeholder="Note (angle, people to call, deadline…)">${esc(r.note)}</textarea></div>`).join('')
  :'<p class="note-hint">Nothing saved yet.</p>';
 document.querySelectorAll('.sv').forEach(el=>{const id=el.dataset.id;
  el.querySelector('.story').onclick=()=>{const r=BM.get()[id];if(r)storyFromRef({id,...r});};
  el.querySelector('.rm:not(.story)').onclick=()=>{if(!confirm('Remove this item from Saved?'))return;
   const a=BM.get();delete a[id];BM.set(a);render();bmBadge();};
  el.querySelector('textarea').oninput=e=>{const a=BM.get();if(a[id]){a[id].note=e.target.value;BM.set(a);}};});}
function dl(name,text,type){const b=new Blob([text],{type});const a=document.createElement('a');
 a.href=URL.createObjectURL(b);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
const today=()=>new Date().toISOString().slice(0,10);
$('x-ris').onclick=()=>{dl('saved-'+today()+'.ris',items().map(r=>{
 const L=[r.kind==='paper'?'TY  - JOUR':(r.kind==='social'?'TY  - ELEC':'TY  - NEWS'),'TI  - '+r.title];
 (r.authors||[]).forEach(a=>L.push('AU  - '+a.replace(/^@/,'')));
 if(r.venue||r.source)L.push((r.kind==='paper'?'JO  - ':'T2  - ')+(r.venue||r.source));
 if(r.published)L.push('DA  - '+r.published.slice(0,10).replace(/-/g,'/'),'PY  - '+r.published.slice(0,4));
 if(r.doi)L.push('DO  - '+r.doi);L.push('UR  - '+r.url);
 if(r.summary)L.push('AB  - '+r.summary);if(r.note)L.push('N1  - '+r.note);
 if(r.lang)L.push('LA  - '+r.lang);L.push('ER  - ');return L.join('\r\n');}).join('\r\n\r\n'),
 'application/x-research-info-systems');};
$('x-csv').onclick=()=>{const q=v=>'"'+String(v||'').replace(/"/g,'""')+'"';
 const h=['saved','published','kind','source','title','url','doi','venue','authors','note','summary'];
 dl('saved-'+today()+'.csv','\ufeff'+[h.join(',')].concat(items().map(r=>[r.saved,r.published,r.kind,
  r.source,r.title,r.url,r.doi,r.venue,(r.authors||[]).join('; '),r.note,r.summary].map(q).join(',')))
  .join('\r\n'),'text/csv');};
$('x-md').onclick=()=>{const txt=items().map(r=>`- ${r.title} — ${r.source}${r.published?', '+r.published.slice(0,10):''}`
 +`${r.doi?' — doi:'+r.doi:''}\n  ${r.url}${r.note?'\n  Note: '+r.note:''}`).join('\n');
 (navigator.clipboard?navigator.clipboard.writeText(txt):Promise.reject()).then(
  ()=>alert('Copied '+items().length+' items to the clipboard.'),
  ()=>dl('saved-'+today()+'.md',txt,'text/markdown'));};
$('x-json').onclick=()=>dl('saved-backup-'+today()+'.json',JSON.stringify(BM.get(),null,1),'application/json');
$('imp').onchange=e=>{const f=e.target.files[0];if(!f)return;f.text().then(t=>{
 let inc;try{inc=JSON.parse(t)}catch(_){alert('This is not a backup file.');return}
 if(!inc||typeof inc!=='object'||Array.isArray(inc)){alert('This is not a backup file.');return}
 const a=BM.get();let n=0;for(const[id,r]of Object.entries(inc)){if(r&&r.url&&r.title&&!a[id]){a[id]=r;n++;}}
 BM.set(a);render();bmBadge();alert(n+' item(s) restored (existing ones kept).');});e.target.value='';};
$('sq').oninput=render;render();
"""


def _controls(items, periods: bool) -> str:
    sources = sorted({i["source"] for i in items}, key=str.lower)
    langs = sorted({i.get("lang") for i in items if i.get("lang")})
    period = ("""<select id="period"><option value="1">Latest run</option>
<option value="3">Last 3 days</option><option value="7">Last week</option>
<option value="14" selected>Last 2 weeks</option><option value="21">Last 3 weeks</option>
<option value="28">Last 4 weeks</option>
</select>""" if periods else "")
    return f"""<div class="controls"><span class="tabs">
<button data-k="all">All</button><button class="on" data-k="news">News</button>
<button data-k="paper">Greek research</button><button data-k="social">Bluesky</button></span>
<input id="q" type="search" placeholder="Filter: word, author, institution…">
{period}<select id="src"><option value="">All sources</option>
{''.join(f'<option>{escape(s)}</option>' for s in sources)}</select>
<select id="lang"><option value="">All languages</option>
{''.join(f'<option value="{escape(l)}">{escape(l.upper())}</option>' for l in langs)}</select>
<select id="sort"><option value="date">Newest first</option>
<option value="buzz">Most covered / shared</option></select>
<span class="count" id="cnt"></span></div>"""


def _errors_html(errors) -> str:
    if not errors:
        return ""
    return ('<details class="errors"><summary>⚠ ' + str(len(errors))
            + ' source(s) had problems on the last run</summary><ul>'
            + "".join(f"<li>{escape(e)}</li>" for e in errors) + "</ul></details>")


def _why(it) -> str:
    m = it.get("metrics") or {}
    parts = []
    if m.get("outlets", 1) > 1:
        names = sorted({it["source"]} | {a["source"] for a in it.get("also", [])})
        parts.append(f'covered by {m["outlets"]} outlets ({", ".join(names[:5])})')
    if m.get("bsky_posts"):
        parts.append(f'🦋 {m["bsky_posts"]} Bluesky posts')
    if m.get("hn_points"):
        parts.append(f'HN ▲{m["hn_points"]}')
    if m.get("news_mentions"):
        parts.append(f'cited in {m["news_mentions"]} news stories')
    if m.get("researcher_shares"):
        parts.append(f'shared by {m["researcher_shares"]} followed researchers')
    return " · ".join(parts)


def _top_html(top: list[dict], bluesky_on: bool) -> str:
    if not top:
        return ""
    rows = "".join(
        f'<li><a class="t" href="{escape(i["url"])}">{escape(i["title"])}</a><br>'
        f'<span class="why">{escape(i["source"])} · {escape(_why(i))}</span></li>' for i in top)
    note = ("" if bluesky_on else
            " <b>Bluesky sharing is not counted yet:</b> add the BSKY_HANDLE and "
            "BSKY_APP_PASSWORD secrets to include it.")
    return f"""<h2>Most covered and shared — last 7 days</h2>
<details class="how"><summary>How is this ranked?</summary>
Each story gets points for: the number of your outlets that covered the same story
(matched by shared DOI or by closely matching headline and opening words), Bluesky posts
linking to any version of it, Hacker News discussion, Greek papers cited in news, and
shares by the Bluesky researchers you follow. Big numbers are damped (logarithms) so
one signal cannot dominate. Treat it as an indicator, not a measurement.{note}</details>
<div class="top"><ol>{rows}</ol></div>"""


def _listing_body(cfg, heading: str, items: list[dict], tz, depth: int, errors=None,
                  downloads: str = "", top: str = "", periods: bool = False) -> str:
    c = Counter(i["kind"] for i in items)
    body = [f'<h2 style="margin-top:8px">{escape(heading)}</h2>',
            f'<p class="count">{c.get("news", 0)} news · {c.get("paper", 0)} Greek-affiliated '
            f'papers · {c.get("social", 0)} Bluesky posts{downloads}</p>',
            _errors_html(errors), top,
            ("<h2>All items</h2>" if top else ""),
            _controls(items, periods),
            f'<div class="grid" id="grid">{"".join(_card(i, tz) for i in items)}</div>'
            '<button id="more">Show more</button>']
    return "\n".join(b for b in body if b)


def _stats_body(days: list[dict]) -> str:
    items = [i for d in days for i in d["items"]]
    papers = [i for i in items if i["kind"] == "paper"]
    by_src = Counter(i["source"] for i in items if i["kind"] == "news")
    inst = Counter(n for p in papers for n in (p.get("paper") or {}).get("greek_institutions", []))
    venues = Counter((p.get("paper") or {}).get("venue") for p in papers
                     if (p.get("paper") or {}).get("venue"))
    lead = sum(1 for p in papers if (p.get("paper") or {}).get("greek_first")
               or (p.get("paper") or {}).get("greek_corresponding"))
    per_day = [(d["date"], len(d["items"])) for d in reversed(days)]
    mx = max([n for _, n in per_day] + [1])

    def table(counter, head, n=15):
        mxc = max(counter.values(), default=1)
        rows = "".join(f'<tr><td>{escape(str(k))}</td><td class="n">{v}</td>'
                       f'<td><span class="bar" style="width:{int(120 * v / mxc)}px"></span></td></tr>'
                       for k, v in counter.most_common(n))
        return f"<table><tr><th>{head}</th><th>Items</th><th></th></tr>{rows}</table>"

    return f"""<h2 style="margin-top:8px">Last {len(days)} days</h2>
<div class="statgrid">
<div class="stat"><b>{sum(1 for i in items if i['kind'] == 'news')}</b>news stories</div>
<div class="stat"><b>{len(papers)}</b>Greek-affiliated papers</div>
<div class="stat"><b>{lead}</b>papers led by Greek authors (first or corresponding)</div>
<div class="stat"><b>{sum(1 for i in items if i['kind'] == 'social')}</b>Bluesky posts</div>
<div class="stat"><b>{sum(1 for p in papers if (p.get('metrics') or {}).get('news_mentions'))}</b>
Greek papers mentioned in news</div></div>
<h2>Items per day</h2><table>{''.join(
        f'<tr><td>{d}</td><td class="n">{n}</td><td><span class="bar" '
        f'style="width:{int(300 * n / mx)}px"></span></td></tr>' for d, n in per_day)}</table>
<h2>Greek institutions (papers)</h2>{table(inst, 'Institution')}
<h2>Journals publishing Greek-affiliated work</h2>{table(venues, 'Journal / server')}
<h2>News sources</h2>{table(by_src, 'Source', 40)}"""


def _rss(cfg, days: list[dict]) -> str:
    site = cfg.get("site", {})
    base = site.get("base_url", "").rstrip("/")
    entries = []
    for d in days[:3]:
        for it in d["items"]:
            pub = parse_date(it.get("published")) or parse_date(d["date"])
            label = KIND_LABEL.get(it["kind"], it["kind"])
            entries.append((pub, f"""<item><title>{xesc(f'[{label}] {it["title"]}')}</title>
<link>{xesc(it['url'])}</link><guid isPermaLink="false">{it['id']}</guid>
<category>{xesc(label)}</category><source url="{xesc(it.get('source_url') or it['url'])}">{xesc(it['source'])}</source>
<pubDate>{pub.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate>
<description>{xesc(it.get('summary', ''))}</description></item>"""))
    entries.sort(key=lambda e: e[0], reverse=True)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>{xesc(site.get('title', 'Science Digest'))}</title>
<link>{xesc(base or 'https://example.org')}</link><description>{xesc(site.get('subtitle', ''))}</description>
{''.join(e[1] for e in entries[:300])}</channel></rss>"""


def _csv(path: Path, day: dict):
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # BOM so Excel reads Greek
        w = csv.writer(f)
        w.writerow(["kind", "published", "source", "title", "url", "authors", "venue",
                    "greek_institutions", "greek_first", "greek_corresponding", "dois",
                    "hn_points", "bsky_posts", "likes", "news_mentions", "buzz", "summary"])
        for it in day["items"]:
            p, m = it.get("paper") or {}, it.get("metrics") or {}
            w.writerow([it["kind"], it.get("published"), it["source"], it["title"], it["url"],
                        "; ".join(it.get("authors", [])), p.get("venue", ""),
                        "; ".join(p.get("greek_institutions", [])), p.get("greek_first", ""),
                        p.get("greek_corresponding", ""), "; ".join(it.get("dois", [])),
                        m.get("hn_points", ""), m.get("bsky_posts", ""), m.get("likes", ""),
                        m.get("news_mentions", ""), m.get("buzz", ""), it.get("summary", "")])


def build_site(cfg: dict, store, out: Path) -> None:
    tz = _tz(cfg)
    if out.exists():
        shutil.rmtree(out)
    (out / "days").mkdir(parents=True)
    (out / "data").mkdir()
    all_days = store.all_days()
    days = [store.load_day(d) for d in all_days]
    if not days:
        (out / "index.html").write_text(_page(cfg, "Science digest",
                                              "<p>No data yet. The first run will fill this page.</p>",
                                              script=False), "utf-8")
        return

    for d in days:
        for it in d["items"]:
            it["_day"] = d["date"]

    show_days = int(cfg.get("site", {}).get("show_days", 28))
    window = [i for d in days[:show_days] for i in d["items"]]
    latest = days[0]["date"]

    # Most covered/shared: one entry per story, last 7 days, only with real signals.
    seen_story, top = set(), []
    week = [i for d in days[:7] for i in d["items"] if i["kind"] in ("news", "paper")]
    for it in sorted(week, key=lambda i: (i.get("metrics") or {}).get("buzz", 0), reverse=True):
        if not _why(it):
            continue
        key = it.get("story") or it["id"]
        tkey = " ".join(it["title"].lower().split())
        if key in seen_story or tkey in seen_story:
            continue
        seen_story.update({key, tkey})
        top.append(it)
        if len(top) == 10:
            break
    bluesky_on = bool(days[0].get("run", {}).get("bluesky_search"))

    for day in days:
        nice = datetime.fromisoformat(day["date"]).strftime("%A %d %B %Y")
        dl = (f' · <a href="../data/{day["date"]}.csv">CSV</a>'
              f' · <a href="../data/{day["date"]}.json">JSON</a>')
        (out / "days" / f"{day['date']}.html").write_text(
            _page(cfg, f"Science digest – {day['date']}",
                  _listing_body(cfg, nice, day["items"], tz, 1, downloads=dl), 1,
                  latest=day["date"]), "utf-8")
        (out / "data" / f"{day['date']}.json").write_text(
            json.dumps(day, ensure_ascii=False), "utf-8")
        _csv(out / "data" / f"{day['date']}.csv", day)

    first = days[min(show_days, len(days)) - 1]["date"]
    heading = f"Last {min(show_days, len(days))} days ({first} → {latest})"
    (out / "index.html").write_text(
        _page(cfg, cfg.get("site", {}).get("title", "Science digest"),
              _listing_body(cfg, heading, window, tz, 0, errors=days[0].get("errors"),
                            downloads=f' · last updated {latest} · '
                                      f'<a href="data/{latest}.csv">today’s CSV</a>',
                            top=_top_html(top, bluesky_on), periods=True),
              latest=latest), "utf-8")

    rows = "".join(
        f'<tr><td><a href="days/{d["date"]}.html">{d["date"]}</a></td>'
        f'<td class="n">{sum(1 for i in d["items"] if i["kind"] == "news")}</td>'
        f'<td class="n">{sum(1 for i in d["items"] if i["kind"] == "paper")}</td>'
        f'<td class="n">{sum(1 for i in d["items"] if i["kind"] == "social")}</td></tr>'
        for d in days)
    (out / "archive.html").write_text(_page(
        cfg, "Archive", "<h2 style='margin-top:8px'>Archive</h2><table><tr><th>Day</th>"
        f"<th>News</th><th>Greek papers</th><th>Bluesky</th></tr>{rows}</table>",
        script=False), "utf-8")
    static = Path(__file__).parent / "static"
    for f in static.iterdir():
        shutil.copy(f, out / f.name)
    (out / "stories.html").write_text(_page(
        cfg, "Story manager", STORIES_BODY, script=False,
        head='<link rel="stylesheet" href="stories.css">',
        tail='<script src="stories.js"></script>'), "utf-8")
    (out / "agenda.html").write_text(_page(
        cfg, "Agenda", AGENDA_BODY, script=False,
        head='<link rel="stylesheet" href="stories.css">',
        tail='<script src="agenda.js"></script>'), "utf-8")
    (out / "clip.html").write_text(_page(
        cfg, "Add to a story", CLIP_BODY, script=False, head=CLIP_CSS,
        tail='<script src="clip.js"></script>'), "utf-8")
    (out / "saved.html").write_text(_page(cfg, "Saved", SAVED_BODY, script=SAVED_JS), "utf-8")
    (out / "stats.html").write_text(_page(cfg, "Statistics", _stats_body(days[:30]),
                                          script=False), "utf-8")
    (out / "feed.xml").write_text(_rss(cfg, days), "utf-8")
    (out / ".nojekyll").write_text("", "utf-8")
