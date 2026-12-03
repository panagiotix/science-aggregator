"""News sources: RSS / Atom / RDF feeds, with feed auto-discovery from a homepage."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin

from . import net
from .util import (canonical_url, clean_text, find_dois, iso, make_id, now_utc,
                   parse_date)

FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/rdf+xml",
              "application/xml", "text/xml")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _child(el, *names):
    for c in el:
        if _local(c.tag) in names:
            return c
    return None


def _children(el, *names):
    return [c for c in el if _local(c.tag) in names]


def _text(el) -> str:
    if el is None:
        return ""
    return "".join(el.itertext()).strip()


class _LinkFinder(HTMLParser):
    def __init__(self):
        super().__init__()
        self.feeds: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag != "link":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        if "alternate" in a.get("rel", "").lower() and a.get("type", "").lower() in FEED_TYPES:
            if a.get("href"):
                self.feeds.append(a["href"])


def discover_feed(page_url: str, body: bytes) -> str | None:
    finder = _LinkFinder()
    try:
        finder.feed(body.decode("utf-8", errors="replace"))
    except Exception:
        return None
    return urljoin(page_url, finder.feeds[0]) if finder.feeds else None


def parse_feed(body: bytes) -> list[dict]:
    """Return raw entries: title, link, published, summary, authors, tags, image."""
    root = ET.fromstring(body)
    kind = _local(root.tag)
    if kind == "rss":
        channel = _child(root, "channel")
        entries = _children(channel, "item") if channel is not None else []
    elif kind == "feed":
        entries = _children(root, "entry")
    elif kind == "rdf":
        entries = _children(root, "item")
    else:
        raise ValueError(f"not a feed (root <{kind}>)")

    out = []
    for e in entries:
        link = ""
        for l in _children(e, "link"):
            href = l.get("href")
            rel = l.get("rel", "alternate")
            if href and rel == "alternate":
                link = href
                break
            if not href and _text(l):
                link = _text(l)
                break
        if not link:
            guid = _child(e, "guid", "id")
            if guid is not None and _text(guid).startswith("http"):
                link = _text(guid)

        date_el = _child(e, "pubdate", "published", "date", "issued", "updated", "modified")
        summary_el = _child(e, "description", "summary", "abstract")
        content_el = _child(e, "encoded", "content")
        authors = []
        for a in _children(e, "author", "creator"):
            name = _child(a, "name")
            authors.append(_text(name) if name is not None else _text(a))
        tags = [c.get("term") or _text(c) for c in _children(e, "category", "subject")]
        image = ""
        for m in _children(e, "content", "thumbnail", "enclosure"):
            url = m.get("url")
            if url and (m.get("medium") == "image" or "image" in (m.get("type") or "")
                        or _local(m.tag) == "thumbnail"):
                image = url
                break
        out.append({
            "title": clean_text(_text(_child(e, "title")), 300),
            "link": link.strip(),
            "published": parse_date(_text(date_el)),
            "summary_raw": _text(summary_el) or _text(content_el),
            "content_raw": _text(content_el),
            "authors": [a for a in authors if a],
            "tags": [t.strip() for t in tags if t and t.strip()][:8],
            "image": image,
        })
    return out


COMMON_PATHS = ("feed/", "feed", "rss", "rss.xml", "feed.xml", "atom.xml", "index.xml",
                "rss/all.xml", "feeds/posts/default")


def _try_feed(url: str) -> list[dict] | None:
    try:
        return parse_feed(net.get(url, retries=0))
    except Exception:
        return None


def resolve_feed(src: dict) -> tuple[str, list[dict]]:
    """Find a working feed for a source and return (feed_url, entries).

    Order: the configured 'feed' → the page itself (it may be a feed) → a feed
    advertised in the page's HTML → common feed addresses on the site.
    """
    tried = []
    if src.get("feed"):
        entries = _try_feed(src["feed"])
        if entries is not None:
            return src["feed"], entries
        tried.append(src["feed"])

    page_url = src["url"]
    try:
        body = net.get(page_url)
    except Exception as e:
        body = b""
        tried.append(f"{page_url} ({e})")
    if body:
        try:
            return page_url, parse_feed(body)
        except (ET.ParseError, ValueError):
            pass
        found = discover_feed(page_url, body)
        if found:
            entries = _try_feed(found)
            if entries is not None:
                return found, entries
            tried.append(found)

    base = page_url if page_url.endswith("/") else page_url + "/"
    roots = [base]
    host_root = urljoin(page_url, "/")
    if host_root != base:
        roots.append(host_root)
    for root in roots:
        for path in COMMON_PATHS:
            cand = urljoin(root, path)
            entries = _try_feed(cand)
            if entries:
                return cand, entries
    raise RuntimeError("no RSS/Atom feed found (the site may not offer one); "
                       "if you know its feed address, add it as 'feed'")


def fetch_source(src: dict, lookback_hours: int) -> list[dict]:
    """Fetch one configured source and return normalised news items."""
    feed_url, entries = resolve_feed(src)
    if src.get("feed") and feed_url != src["feed"]:
        print(f"    note: configured feed failed, used {feed_url}")

    cutoff = now_utc() - timedelta(hours=lookback_hours)
    keywords = [k.lower() for k in src.get("keywords", [])]
    items = []
    for en in entries:
        if not en["link"] or not en["title"]:
            continue
        pub: datetime | None = en["published"]
        if pub and pub < cutoff:
            continue
        summary = clean_text(en["summary_raw"], 400)
        if keywords:
            hay = (en["title"] + " " + summary).lower()
            if not any(k in hay for k in keywords):
                continue
        link = canonical_url(en["link"])
        items.append({
            "id": make_id("news", link),
            "kind": "news",
            "title": en["title"],
            "url": link,
            "source": src["name"],
            "source_url": src.get("url", ""),
            "lang": src.get("lang", "en"),
            "section": src.get("section", ""),
            "published": iso(pub),
            "summary": summary,
            "authors": en["authors"][:6],
            "tags": en["tags"],
            "image": en["image"],
            "dois": find_dois(en["link"], en["summary_raw"], en["content_raw"])[:5],
            "metrics": {},
        })
    return items[: int(src.get("max_items", 40))]
