"""Bluesky posts by Greek researchers, plus circulation metrics for links.

* Posts from listed accounts use the public AppView (no login needed).
* Keyword search and "how many Bluesky posts link to this story" need a login:
  set BSKY_HANDLE and BSKY_APP_PASSWORD (an *app password*, not your real one).
* Hacker News mentions come from the free Algolia HN API (no key).

X/Twitter is not included: its API is paid and reading posts at any useful
volume costs a monthly subscription.
"""

from __future__ import annotations

import os
from datetime import timedelta
from urllib.parse import quote

from . import net
from .util import canonical_url, clean_text, domain, iso, make_id, now_utc, parse_date

PUBLIC = "https://public.api.bsky.app/xrpc"
PDS = "https://bsky.social/xrpc"


class Bluesky:
    def __init__(self):
        self.token: str | None = None
        handle = os.environ.get("BSKY_HANDLE")
        pwd = os.environ.get("BSKY_APP_PASSWORD")
        if handle and pwd:
            try:
                s = net.post_json(f"{PDS}/com.atproto.server.createSession",
                                  {"identifier": handle, "password": pwd})
                self.token = s.get("accessJwt")
            except Exception as e:  # keep running without search
                print(f"[bluesky] login failed: {e}")

    @property
    def can_search(self) -> bool:
        return bool(self.token)

    def _auth(self):
        return {"Authorization": f"Bearer {self.token}"}

    # -- posts by accounts ------------------------------------------------
    def author_posts(self, handle: str, lookback_hours: int, keywords: list[str]) -> list[dict]:
        data = net.get_json(f"{PUBLIC}/app.bsky.feed.getAuthorFeed",
                            {"actor": handle, "limit": 50, "filter": "posts_no_replies"})
        cutoff = now_utc() - timedelta(hours=lookback_hours)
        out = []
        for fv in data.get("feed", []):
            if fv.get("reason"):  # skip reposts of other people's posts
                continue
            post = fv.get("post") or {}
            item = _post_to_item(post, via=f"@{handle}")
            if not item:
                continue
            pub = parse_date(item["published"])
            if pub and pub < cutoff:
                continue
            if keywords and not _matches(item, keywords):
                continue
            out.append(item)
        return out

    # -- keyword search (needs login) --------------------------------------
    def search(self, query: str, lookback_hours: int, lang: str | None, limit: int = 50):
        if not self.can_search:
            return []
        since = iso(now_utc() - timedelta(hours=lookback_hours))
        data = net.get_json(f"{PDS}/app.bsky.feed.searchPosts", {
            "q": query, "sort": "latest", "since": since, "lang": lang, "limit": limit,
        }, headers=self._auth())
        return [i for i in (_post_to_item(p, via=f"search: {query}")
                            for p in data.get("posts", [])) if i]

    # -- link circulation (needs login) ------------------------------------
    def url_mentions(self, url: str, since_days: int = 7) -> dict | None:
        if not self.can_search:
            return None
        since = iso(now_utc() - timedelta(days=since_days))
        data = net.get_json(f"{PDS}/app.bsky.feed.searchPosts", {
            "q": domain(url) or url, "url": url, "since": since, "limit": 100,
        }, headers=self._auth())
        posts = data.get("posts", [])
        return {
            "bsky_posts": len(posts),
            "bsky_likes": sum(p.get("likeCount", 0) for p in posts),
            "bsky_reposts": sum(p.get("repostCount", 0) for p in posts),
        }


def _matches(item, keywords):
    hay = (item["title"] + " " + item["summary"]).lower()
    return any(k.lower() in hay for k in keywords)


def _post_to_item(post: dict, via: str) -> dict | None:
    rec = post.get("record") or {}
    text = rec.get("text") or ""
    author = post.get("author") or {}
    uri = post.get("uri") or ""
    if not uri or not text:
        return None
    rkey = uri.rsplit("/", 1)[-1]
    handle = author.get("handle") or author.get("did")
    url = f"https://bsky.app/profile/{handle}/post/{rkey}"

    # Pull the first external link (the article the researcher is sharing).
    link = ""
    embed = rec.get("embed") or {}
    ext = embed.get("external") or (embed.get("media") or {}).get("external") or {}
    if ext.get("uri"):
        link = ext["uri"]
    else:
        for facet in rec.get("facets") or []:
            for feat in facet.get("features") or []:
                if feat.get("uri"):
                    link = feat["uri"]
                    break
            if link:
                break
    return {
        "id": make_id("bsky", uri),
        "kind": "social",
        "title": clean_text(text, 140),
        "url": url,
        "source": author.get("displayName") or handle,
        "source_url": f"https://bsky.app/profile/{handle}",
        "lang": (rec.get("langs") or [""])[0],
        "section": via,
        "published": iso(parse_date(rec.get("createdAt") or post.get("indexedAt"))),
        "summary": clean_text(text, 600),
        "authors": [f"@{handle}"],
        "tags": [],
        "image": "",
        "dois": [],
        "linked_url": canonical_url(link) if link else "",
        "linked_title": clean_text(ext.get("title"), 200) if ext else "",
        "metrics": {
            "likes": post.get("likeCount", 0),
            "reposts": post.get("repostCount", 0),
            "replies": post.get("replyCount", 0),
            "quotes": post.get("quoteCount", 0),
        },
    }


def hn_mentions(url: str) -> dict | None:
    """Stories on Hacker News that link to this URL (points and comments)."""
    data = net.get_json("https://hn.algolia.com/api/v1/search", {
        "query": url, "restrictSearchableAttributes": "url", "tags": "story",
        "hitsPerPage": 20,
    })
    target = canonical_url(url).split("://", 1)[-1].rstrip("/")
    hits = [h for h in data.get("hits", [])
            if canonical_url(h.get("url") or "").split("://", 1)[-1].rstrip("/") == target]
    if not hits:
        return {"hn_points": 0, "hn_comments": 0}
    top = max(hits, key=lambda h: h.get("points") or 0)
    return {
        "hn_points": sum(h.get("points") or 0 for h in hits),
        "hn_comments": sum(h.get("num_comments") or 0 for h in hits),
        "hn_url": f"https://news.ycombinator.com/item?id={quote(str(top.get('objectID')))}",
    }


def buzz_score(m: dict) -> float:
    """One number for ranking how widely something circulates.

    Logarithms stop a single huge signal (e.g. 900 Hacker News points) from
    swamping everything else; each extra outlet covering a story counts a lot,
    because it is the most reliable signal available without paid services.
    """
    from math import log2
    return (15 * max(m.get("outlets", 1) - 1, 0)
            + 8 * log2(1 + m.get("bsky_posts", 0))
            + 3 * log2(1 + m.get("bsky_likes", 0) + m.get("bsky_reposts", 0))
            + 2 * log2(1 + m.get("hn_points", 0) + m.get("hn_comments", 0))  # tech audience: weak signal
            + 10 * m.get("news_mentions", 0)
            + 6 * m.get("researcher_shares", 0)
            + 3 * log2(1 + m.get("likes", 0) + 2 * m.get("reposts", 0)))
