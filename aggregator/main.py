"""Command-line entry point.

    python -m aggregator run        # collect today's items, refresh metrics, build site
    python -m aggregator render     # rebuild the website from data/ only
"""

from __future__ import annotations

import argparse
import sys
import time
import tomllib
from datetime import datetime
from pathlib import Path

from . import cluster, feeds, papers, render, social, sources_admin
from .store import Store
from .util import iso, now_utc

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def local_today(cfg: dict) -> str:
    tz = cfg.get("site", {}).get("timezone", "Europe/Athens")
    if ZoneInfo:
        return datetime.now(ZoneInfo(tz)).date().isoformat()
    return now_utc().date().isoformat()


def _step(errors: list, label: str, fn, *a, **kw):
    """Run one source; record failures instead of stopping the whole run."""
    t0 = time.time()
    try:
        res = fn(*a, **kw)
        print(f"  ✓ {label}: {len(res) if hasattr(res, '__len__') else 'ok'} "
              f"({time.time() - t0:.1f}s)")
        return res
    except Exception as e:
        msg = f"{label}: {e}"
        print(f"  ✗ {msg}")
        errors.append(msg)
        return []


def collect(cfg: dict, store: Store, today: str) -> dict:
    day = store.load_day(today)
    existing = {i["id"] for i in day["items"]}
    errors: list[str] = []
    new: list[dict] = []

    def add(items):
        for it in items:
            if it["id"] in existing or not store.is_new(it["id"]):
                continue
            it["first_seen"] = today
            existing.add(it["id"])
            store.mark(it["id"], today)
            new.append(it)

    news_cfg = cfg.get("news", {})
    lookback = int(news_cfg.get("lookback_hours", 36))
    print("News sources")
    for src in cfg.get("sources", []):
        if src.get("enabled", True):
            add(_step(errors, src["name"], feeds.fetch_source, src, lookback))

    print("Greek-affiliated papers")
    pcfg = cfg.get("papers", {})
    lists = []
    if pcfg.get("openalex", {}).get("enabled", True):
        lists.append(_step(errors, "OpenAlex", papers.openalex_greek, pcfg.get("openalex", {})))
    if pcfg.get("europepmc", {}).get("enabled", True):
        lists.append(_step(errors, "Europe PMC", papers.europepmc_greek, pcfg.get("europepmc", {})))
    add(papers.merge_papers(lists))

    print("Bluesky")
    bcfg = cfg.get("bluesky", {})
    bsky = social.Bluesky()
    b_hours = int(bcfg.get("lookback_hours", 36))
    kw = bcfg.get("keywords", [])
    for handle in bcfg.get("accounts", []):
        add(_step(errors, f"@{handle}", bsky.author_posts, handle, b_hours, kw))
    if bcfg.get("searches") and not bsky.can_search:
        errors.append("Bluesky search skipped: set BSKY_HANDLE and BSKY_APP_PASSWORD secrets")
    for q in bcfg.get("searches", []):
        if bsky.can_search:
            add(_step(errors, f"search '{q}'", bsky.search, q, b_hours, bcfg.get("search_lang")))

    day["items"].extend(new)
    day["errors"] = errors
    day["run"] = {"last_run": iso(now_utc()), "new_items": len(new),
                  "bluesky_search": bsky.can_search}
    store.save_day(day)
    return {"day": day, "bsky": bsky, "new": len(new)}


def enrich(cfg: dict, store: Store, bsky: social.Bluesky) -> None:
    """Cross-reference items and refresh circulation metrics for recent days."""
    mcfg = cfg.get("metrics", {})
    refresh_days = int(mcfg.get("refresh_days", 3))
    max_checks = int(mcfg.get("max_checks_per_run", 400))
    days = store.recent_days(max(refresh_days, 14))
    all_items = [i for d in days for i in d["items"]]

    # 1) Which papers are discussed in the news or by researchers on Bluesky?
    doi_refs: dict[str, list[str]] = {}
    url_refs: dict[str, list[str]] = {}
    for it in all_items:
        if it["kind"] in ("news", "social"):
            for doi in it.get("dois", []):
                doi_refs.setdefault(doi, []).append(it["id"])
            if it.get("linked_url"):
                url_refs.setdefault(it["linked_url"], []).append(it["id"])
    for it in all_items:
        m = it.setdefault("metrics", {})
        if it["kind"] == "paper" and it["dois"]:
            m["news_mentions"] = len(doi_refs.get(it["dois"][0], []))
        if it["kind"] == "news":
            m["researcher_shares"] = len(url_refs.get(it["url"], []))

    # 1b) Same story covered by several outlets (no login or API needed).
    for cid, members in cluster.cluster(all_items).items():
        outlets = sorted({m["source"] for m in members})
        for it in members:
            it["story"] = cid
            it["metrics"]["outlets"] = len(outlets)
            seen_src = {it["source"]}
            it["also"] = []
            for o in members:
                if o["source"] not in seen_src:
                    seen_src.add(o["source"])
                    it["also"].append({"source": o["source"], "title": o["title"],
                                       "url": o["url"]})

    # 2) DOIs cited in news stories: look up journal + whether authors are Greek.
    lookups = 0
    for it in all_items:
        if it["kind"] == "news" and it.get("dois") and "doi_info" not in it and lookups < 40:
            info = papers.crossref_lookup(it["dois"][0])
            it["doi_info"] = info or {}
            lookups += 1

    # 3) Circulation: Hacker News + Bluesky link mentions, for the last few days.
    checks = 0
    recent = days[:refresh_days]
    for d in recent:
        for it in d["items"]:
            if it["kind"] not in ("news", "paper") or checks >= max_checks:
                continue
            url = it["url"]
            m = it.setdefault("metrics", {})
            try:
                if mcfg.get("hacker_news", True):
                    m.update(social.hn_mentions(url) or {})
                if mcfg.get("bluesky_links", True) and bsky.can_search:
                    m.update(bsky.url_mentions(url) or {})
                m["checked"] = iso(now_utc())
            except Exception as e:
                print(f"  metrics failed for {url}: {e}")
            checks += 1
            time.sleep(float(mcfg.get("pause_seconds", 0.3)))
    # 4) Scores. A story's score adds up the shares of every outlet's version of it.
    stories: dict[str, dict] = {}
    for it in all_items:
        if it.get("story"):
            agg = stories.setdefault(it["story"], {})
            for k in ("hn_points", "hn_comments", "bsky_posts", "bsky_likes", "bsky_reposts",
                      "researcher_shares"):
                agg[k] = agg.get(k, 0) + (it["metrics"].get(k) or 0)
            agg["outlets"] = it["metrics"].get("outlets", 1)
    for it in all_items:
        m = it["metrics"]
        m["buzz"] = round(social.buzz_score(stories.get(it.get("story"), m)), 1)
    for d in days:
        store.save_day(d)
    print(f"Metrics refreshed for {checks} items")


def add_source_cmd(args) -> int:
    import os
    if args.from_issue:
        src = sources_admin.parse_issue_body(os.environ.get("ISSUE_BODY", ""))
    else:
        src = {k: v for k, v in {"name": args.name, "url": args.url, "feed": args.feed,
                                  "lang": args.lang, "section": args.section}.items() if v}
    added, res = False, {}
    try:
        sources_admin.validate(src)
        res = sources_admin.check_source(src)
        if res["ok"]:
            if not src.get("feed") and res["feed"] != src["url"]:
                src["feed"] = res["feed"]  # pin the feed that worked
            sources_admin.append_source(Path(args.config), src)
            added = True
    except ValueError as e:
        res = {"ok": False, "error": str(e)}
    msg = sources_admin.report_markdown(src, res, added)
    print(msg)
    if args.report:
        Path(args.report).write_text(msg, "utf-8")
    return 0 if added else 1


def check_cmd(cfg: dict) -> int:
    bad = 0
    for src in cfg.get("sources", []):
        res = sources_admin.check_source(src)
        if res["ok"]:
            print(f"✓ {src['name']}: {res['entries']} items, latest {res['latest']} — {res['feed']}")
        else:
            bad += 1
            print(f"✗ {src['name']}: {res['error']}")
    print(f"\n{bad} source(s) without a working feed")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="aggregator")
    ap.add_argument("command", choices=["run", "render", "add-source", "check"])
    ap.add_argument("--name")
    ap.add_argument("--url")
    ap.add_argument("--feed")
    ap.add_argument("--lang")
    ap.add_argument("--section")
    ap.add_argument("--from-issue", action="store_true",
                    help="read the source from the ISSUE_BODY environment variable")
    ap.add_argument("--report", help="write a Markdown result here (for the issue comment)")
    ap.add_argument("--config", default=str(ROOT / "config.toml"))
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--site", default=str(ROOT / "site"))
    ap.add_argument("--no-metrics", action="store_true", help="skip circulation lookups")
    args = ap.parse_args(argv)

    if args.command == "add-source":
        return add_source_cmd(args)
    cfg = load_config(Path(args.config))
    if args.command == "check":
        return check_cmd(cfg)
    store = Store(Path(args.data))
    if args.command == "run":
        today = local_today(cfg)
        print(f"Collecting for {today}")
        res = collect(cfg, store, today)
        if not args.no_metrics:
            enrich(cfg, store, res["bsky"])
        store.save_seen()
        print(f"{res['new']} new items")
    render.build_site(cfg, store, Path(args.site))
    print(f"Site written to {args.site}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
