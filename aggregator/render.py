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
        out.append(_badge(f'shared by Greek researchers ×{m["researcher_shares"]}', "hot"))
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

    summary = it.get("summary") or ""
    if kind == "social":
        title_html = f'<a href="{escape(it["url"])}">{escape(summary[:280])}</a>'
        summary = ""
    else:
        title_html = f'<a href="{escape(it["url"])}">{escape(it["title"])}</a>'

    search_blob = " ".join([it["title"], it.get("summary", ""), it["source"],
                            " ".join(it.get("authors", [])),
                            " ".join(p.get("greek_institutions", []))]).lower()
    return f"""
<article class="card {kind}" data-kind="{kind}" data-source="{escape(it['source'])}"
  data-lang="{escape(it.get('lang') or '')}"
  data-date="{escape(it.get('published') or '')}" data-buzz="{m.get('buzz', 0)}"
  data-text="{escape(search_blob)}">
  <h3>{title_html}</h3>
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
footer{color:var(--muted);font-size:12px;text-align:center;padding:30px}
@media (max-width:600px){header h1{font-size:22px}.grid{grid-template-columns:1fr}}
"""

JS = """
const cards=[...document.querySelectorAll('#grid .card')];const q=document.getElementById('q');
const src=document.getElementById('src');const lang=document.getElementById('lang');const sort=document.getElementById('sort');
const grid=document.getElementById('grid');const cnt=document.getElementById('cnt');let kind='all';
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{
 document.querySelectorAll('.tabs button').forEach(x=>x.classList.remove('on'));
 b.classList.add('on');kind=b.dataset.k;apply();});
function apply(){const t=(q.value||'').toLowerCase();const s=src.value;let n=0;
 const sorted=[...cards].sort((a,b)=>sort.value==='buzz'?(+b.dataset.buzz)-(+a.dataset.buzz)
  :(b.dataset.date||'').localeCompare(a.dataset.date||''));
 sorted.forEach(c=>{grid.appendChild(c);const ok=(kind==='all'||c.dataset.kind===kind)&&
  (!s||c.dataset.source===s)&&(!lang.value||c.dataset.lang===lang.value)&&(!t||c.dataset.text.includes(t));c.style.display=ok?'':'none';
  if(ok)n++;});cnt.textContent=n+' items';}
[q,src,sort,lang].forEach(e=>e&&e.addEventListener('input',apply));apply();
"""


def _page(cfg, title, body, depth=0, script=True) -> str:
    site = cfg.get("site", {})
    up = "../" * depth
    return f"""<!doctype html><html lang="{escape(site.get('lang', 'en'))}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>{CSS}</style>
<link rel="alternate" type="application/rss+xml" href="{up}feed.xml" title="RSS"></head><body>
<header><h1>{escape(site.get('title', 'Science Digest'))}</h1>
<p class="sub">{escape(site.get('subtitle', ''))}</p>
<nav><a href="{up}index.html">Today</a><a href="{up}archive.html">Archive</a>
<a href="{up}stats.html">Statistics</a><a href="{up}feed.xml">RSS</a></nav></header>
<main>{body}</main>
<footer>Updated automatically every day · data in <code>data/</code> ·
metadata and links only; read the full stories at their sources.</footer>
{f'<script>{JS}</script>' if script else ''}</body></html>"""


def _day_body(cfg, day: dict, tz, top_week: list[dict], depth: int) -> str:
    items = day["items"]
    c = Counter(i["kind"] for i in items)
    sources = sorted({i["source"] for i in items}, key=str.lower)
    langs = sorted({i.get("lang") for i in items if i.get("lang")})
    up = "../" * depth
    nice = datetime.fromisoformat(day["date"]).strftime("%A %d %B %Y")
    body = [f'<h2 style="margin-top:8px">{nice}</h2>',
            f'<p class="count">{c.get("news", 0)} news · {c.get("paper", 0)} Greek-affiliated '
            f'papers · {c.get("social", 0)} Bluesky posts · '
            f'<a href="{up}data/{day["date"]}.csv">CSV</a> · '
            f'<a href="{up}data/{day["date"]}.json">JSON</a></p>']
    if day.get("errors"):
        body.append('<details class="errors"><summary>⚠ ' + str(len(day["errors"]))
                    + ' source(s) had problems on the last run</summary><ul>'
                    + "".join(f"<li>{escape(e)}</li>" for e in day["errors"]) + "</ul></details>")
    if top_week:
        body.append("<h2>Most circulated this week</h2><div class='grid'>"
                    + "".join(_card(i, tz) for i in top_week) + "</div><h2>Today’s items</h2>")
    body.append(f"""<div class="controls"><span class="tabs">
<button class="on" data-k="all">All</button><button data-k="news">News</button>
<button data-k="paper">Greek research</button><button data-k="social">Bluesky</button></span>
<input id="q" type="search" placeholder="Filter: word, author, institution…">
<select id="src"><option value="">All sources</option>
{''.join(f'<option>{escape(s)}</option>' for s in sources)}</select>
<select id="lang"><option value="">All languages</option>
{''.join(f'<option value="{escape(l)}">{escape(l.upper())}</option>' for l in langs)}</select>
<select id="sort"><option value="date">Newest first</option>
<option value="buzz">Most circulated</option></select><span class="count" id="cnt"></span></div>
<div class="grid" id="grid">{''.join(_card(i, tz) for i in items)}</div>""")
    return "\n".join(body)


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

    week = [i for d in days[:7] for i in d["items"] if i["kind"] in ("news", "paper")]
    top_week = sorted([i for i in week if (i.get("metrics") or {}).get("buzz", 0) > 0],
                      key=lambda i: i["metrics"]["buzz"], reverse=True)[:6]

    for i, day in enumerate(days):
        (out / "days" / f"{day['date']}.html").write_text(
            _page(cfg, f"Science digest – {day['date']}", _day_body(cfg, day, tz, [], 1), 1),
            "utf-8")
        (out / "data" / f"{day['date']}.json").write_text(
            json.dumps(day, ensure_ascii=False), "utf-8")
        _csv(out / "data" / f"{day['date']}.csv", day)

    (out / "index.html").write_text(
        _page(cfg, cfg.get("site", {}).get("title", "Science digest"),
              _day_body(cfg, days[0], tz, top_week, 0)), "utf-8")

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
    (out / "stats.html").write_text(_page(cfg, "Statistics", _stats_body(days[:30]),
                                          script=False), "utf-8")
    (out / "feed.xml").write_text(_rss(cfg, days), "utf-8")
    (out / ".nojekyll").write_text("", "utf-8")
