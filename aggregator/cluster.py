"""Group news items that report the same story, across outlets.

Two stories are linked when they cite the same DOI, or when their titles and
opening lines share enough distinctive words. The threshold is deliberately
strict: a missed match costs less than a false one.
"""

from __future__ import annotations

import re
import unicodedata

STOP = set("""
a an the and or but of in on at to for from by with without about into over under after before
as is are was were be been being it its this that these those their there they them we our you
your he she his her not no new study studies research researchers scientists science says say
said how why what when where who which may might could can will would just more most than also
le la les un une des du de et ou en au aux dans par pour sur avec sans ce cette ces son sa ses
leur leurs qui que quoi est sont être été plus moins comme mais pas ne nous vous ils elles
étude chercheurs chercheuses scientifiques science sciences selon nouvelle nouveau
""".split())
WORD = re.compile(r"[^\W\d_]{4,}", re.U)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def keywords(item: dict) -> set[str]:
    text = item.get("title", "") + " " + " ".join((item.get("summary") or "").split()[:35])
    words = {_strip_accents(w.lower()) for w in WORD.findall(text)}
    # crude plural folding so "volcanoes"/"volcano" match
    return {w[:-1] if w.endswith("s") and len(w) > 5 else w for w in words} - STOP


_COMMON: set[str] = set()


def title_keys(item: dict) -> set[str]:
    return keywords({"title": item.get("title", "")}) - _COMMON


def _close_in_time(a: dict, b: dict, days: int = 4) -> bool:
    from .util import parse_date
    da, db = parse_date(a.get("published")), parse_date(b.get("published"))
    if not da or not db:
        return True
    return abs((da - db).total_seconds()) <= days * 86400


def same_story(a: dict, b: dict, ka: set, kb: set) -> bool:
    if set(a.get("dois", [])) & set(b.get("dois", [])):
        return True
    if not _close_in_time(a, b):
        return False
    shared = ka & kb
    if len(shared) < 5:
        return False
    jaccard = len(shared) / len(ka | kb)
    # Headlines must also overlap: avoids matching two different stories on one topic.
    ta, tb = title_keys(a), title_keys(b)
    title_shared = ta & tb
    title_ratio = len(title_shared) / max(1, min(len(ta), len(tb)))
    return jaccard >= 0.28 and len(title_shared) >= 3 and title_ratio >= 0.4


def cluster(items: list[dict]) -> dict[str, list[dict]]:
    """Return {cluster_id: [items]} for news items; singletons included."""
    news = [i for i in items if i["kind"] == "news"]
    keys = {i["id"]: keywords(i) for i in news}
    # Words found in many items (boilerplate, very common topics) cannot link stories.
    from collections import Counter
    df = Counter(w for k in keys.values() for w in k)
    common = {w for w, n in df.items() if n > max(8, 0.05 * len(news))}
    keys = {k: v - common for k, v in keys.items()}
    global _COMMON
    _COMMON = common
    parent = {i["id"]: i["id"] for i in news}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for idx, a in enumerate(news):
        for b in news[idx + 1:]:
            if a["source"] == b["source"]:
                continue
            if same_story(a, b, keys[a["id"]], keys[b["id"]]):
                parent[find(a["id"])] = find(b["id"])

    groups: dict[str, list[dict]] = {}
    for i in news:
        groups.setdefault(find(i["id"]), []).append(i)
    return groups
