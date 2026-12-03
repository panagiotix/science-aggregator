"""Scholarly sources for papers with Greek affiliations.

* OpenAlex  – all disciplines; filters on institution country = GR.
             Needs a free API key (env OPENALEX_API_KEY) since Feb 2026.
* Europe PMC – life sciences + preprints; searches affiliation text for Greece.
* Crossref  – used only to enrich DOIs found in news stories (no key needed).

Google Scholar has no official API and its terms forbid automated querying,
so it is deliberately not scraped. OpenAlex covers a comparable set of works.
"""

from __future__ import annotations

import os
import re
from datetime import timedelta

from . import net
from .util import clean_text, iso, make_id, now_utc, parse_date

GREEK_COUNTRY = re.compile(r"\b(greece|hellas|hellenic|ελλάδα|ελλάς|ελληνικ)", re.I)
GREEK_PLACES = re.compile(
    r"\b(athens|thessaloniki|patras|heraklion|ioannina|volos|larissa|crete|xanthi|"
    r"komotini|chania|rethymno|mytilene|corfu|kalamata|kozani|alexandroupolis|"
    r"piraeus|serres|lamia|chios|samos|rhodes|thessaly|peloponnese|aegean|"
    r"αθήνα|θεσσαλονίκη|πάτρα|ηράκλειο|ιωάννινα|βόλος|λάρισα)\b", re.I)
NOT_GREEK = re.compile(r"\b(georgia|ohio|usa|united states|\bga\b|\boh\b|tennessee|alabama)\b", re.I)


def is_greek_affiliation(text: str) -> bool:
    if not text:
        return False
    if GREEK_COUNTRY.search(text):
        return True
    return bool(GREEK_PLACES.search(text)) and not NOT_GREEK.search(text)


def _abstract_from_index(inv: dict | None) -> str:
    if not inv:
        return ""
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))


def _paper(doi, title, url, source, published, summary, extra) -> dict:
    doi = (doi or "").lower().replace("https://doi.org/", "") or None
    return {
        "id": make_id("paper", doi or url or title),
        "kind": "paper",
        "title": clean_text(title, 300),
        "url": url or (f"https://doi.org/{doi}" if doi else ""),
        "source": source,
        "source_url": "",
        "lang": "en",
        "section": "",
        "published": published,
        "summary": clean_text(summary, 600),
        "authors": extra.pop("authors", []),
        "tags": extra.pop("tags", []),
        "image": "",
        "dois": [doi] if doi else [],
        "metrics": {},
        "paper": extra,
    }


# --------------------------------------------------------------------- OpenAlex

OPENALEX_SELECT = ",".join([
    "id", "doi", "title", "publication_date", "type", "authorships", "primary_location",
    "cited_by_count", "open_access", "primary_topic", "abstract_inverted_index",
    "language",
])


def openalex_greek(cfg: dict) -> list[dict]:
    key = os.environ.get("OPENALEX_API_KEY", "")
    if not key:
        raise RuntimeError("OPENALEX_API_KEY not set (free key at openalex.org/settings/api)")
    days = int(cfg.get("lookback_days", 3))
    since = (now_utc() - timedelta(days=days)).date().isoformat()
    until = now_utc().date().isoformat()
    filters = [
        "institutions.country_code:GR",
        f"from_publication_date:{since}",
        f"to_publication_date:{until}",
        "type:" + "|".join(cfg.get("types", ["article", "preprint", "review", "letter"])),
    ]
    if cfg.get("extra_filter"):
        filters.append(cfg["extra_filter"])
    params = {
        "filter": ",".join(filters),
        "sort": "publication_date:desc",
        "per_page": min(int(cfg.get("max_results", 100)), 100),
        "select": OPENALEX_SELECT,
        "api_key": key,
    }
    if cfg.get("search"):
        params["search"] = cfg["search"]
    data = net.get_json("https://api.openalex.org/works", params)

    max_authors = int(cfg.get("max_authors", 50))
    out = []
    for w in data.get("results", []):
        auths = w.get("authorships") or []
        if len(auths) > max_authors:
            continue  # skip mega-collaborations where Greece is a minor partner
        names, greek_names, greek_insts = [], [], []
        greek_first = greek_last = greek_corr = False
        for i, a in enumerate(auths):
            name = (a.get("author") or {}).get("display_name") or ""
            names.append(name)
            countries = set(a.get("countries") or [])
            insts = a.get("institutions") or []
            countries |= {inst.get("country_code") for inst in insts}
            if "GR" in countries:
                greek_names.append(name)
                for inst in insts:
                    if inst.get("country_code") == "GR":
                        n = inst.get("display_name")
                        if n and n not in greek_insts:
                            greek_insts.append(n)
                if i == 0:
                    greek_first = True
                if i == len(auths) - 1:
                    greek_last = True
                if a.get("is_corresponding"):
                    greek_corr = True
        loc = w.get("primary_location") or {}
        venue = (loc.get("source") or {}).get("display_name") or ""
        oa = w.get("open_access") or {}
        topic = (w.get("primary_topic") or {})
        landing = loc.get("landing_page_url") or w.get("doi") or w.get("id")
        out.append(_paper(
            w.get("doi"), w.get("title") or "", landing, "OpenAlex",
            w.get("publication_date"), _abstract_from_index(w.get("abstract_inverted_index")),
            {
                "authors": names[:8] + (["et al."] if len(names) > 8 else []),
                "tags": [t for t in [topic.get("display_name"),
                                     (topic.get("field") or {}).get("display_name")] if t],
                "venue": venue,
                "type": w.get("type"),
                "openalex_id": w.get("id"),
                "n_authors": len(auths),
                "greek_authors": greek_names[:10],
                "greek_institutions": greek_insts[:8],
                "greek_first": greek_first,
                "greek_last": greek_last,
                "greek_corresponding": greek_corr,
                "cited_by": w.get("cited_by_count", 0),
                "open_access": bool(oa.get("is_oa")),
                "oa_url": oa.get("oa_url") or "",
            },
        ))
    return out


# ------------------------------------------------------------------- Europe PMC

def europepmc_greek(cfg: dict) -> list[dict]:
    days = int(cfg.get("lookback_days", 3))
    since = (now_utc() - timedelta(days=days)).date().isoformat()
    until = now_utc().date().isoformat()
    q = (f'(AFF:"Greece" OR AFF:"Hellas" OR AFF:"Hellenic") '
         f"AND FIRST_PDATE:[{since} TO {until}]")
    if cfg.get("query"):
        q = f"({cfg['query']}) AND {q}"
    data = net.get_json("https://www.ebi.ac.uk/europepmc/webservices/rest/search", {
        "query": q, "format": "json", "resultType": "core",
        "pageSize": min(int(cfg.get("max_results", 100)), 1000), "sort": "P_PDATE_D desc",
    })
    max_authors = int(cfg.get("max_authors", 50))
    out = []
    for r in (data.get("resultList") or {}).get("result", []):
        authors = ((r.get("authorList") or {}).get("author")) or []
        if len(authors) > max_authors:
            continue
        names, greek_names, greek_affs = [], [], []
        greek_first = greek_last = False
        for i, a in enumerate(authors):
            name = a.get("fullName") or ""
            names.append(name)
            affs = [d.get("affiliation", "") for d in
                    ((a.get("authorAffiliationDetailsList") or {}).get("authorAffiliation") or [])]
            if any(is_greek_affiliation(x) for x in affs):
                greek_names.append(name)
                for x in affs:
                    if is_greek_affiliation(x):
                        short = x.split(",")[0:2]
                        s = ", ".join(p.strip() for p in short)
                        if s and s not in greek_affs:
                            greek_affs.append(s)
                greek_first |= i == 0
                greek_last |= i == len(authors) - 1
        if not greek_names:
            continue  # query matched loosely; keep only confirmed Greek affiliations
        src = r.get("source")
        pid = r.get("id")
        url = (f"https://doi.org/{r['doi']}" if r.get("doi")
               else f"https://europepmc.org/article/{src}/{pid}")
        is_preprint = src == "PPR"
        out.append(_paper(
            r.get("doi"), r.get("title") or "", url, "Europe PMC",
            r.get("firstPublicationDate"), r.get("abstractText") or "",
            {
                "authors": names[:8] + (["et al."] if len(names) > 8 else []),
                "tags": (["preprint"] if is_preprint else []) + [
                    k for k in ((r.get("keywordList") or {}).get("keyword") or [])[:4]],
                "venue": (((r.get("journalInfo") or {}).get("journal") or {}).get("title")
                          or r.get("bookOrReportDetails", {}).get("publisher", "")
                          or ("Preprint" if is_preprint else "")),
                "type": "preprint" if is_preprint else "article",
                "pmid": r.get("pmid"),
                "n_authors": len(authors),
                "greek_authors": greek_names[:10],
                "greek_institutions": greek_affs[:8],
                "greek_first": greek_first,
                "greek_last": greek_last,
                "greek_corresponding": False,
                "cited_by": r.get("citedByCount", 0),
                "open_access": r.get("isOpenAccess") == "Y",
                "oa_url": "",
            },
        ))
    return out


def merge_papers(lists: list[list[dict]]) -> list[dict]:
    """Merge duplicates (same DOI) across databases, keeping the richest record."""
    by_key: dict[str, dict] = {}
    for lst in lists:
        for p in lst:
            key = p["dois"][0] if p["dois"] else p["id"]
            if key not in by_key:
                p["paper"]["found_in"] = [p["source"]]
                by_key[key] = p
                continue
            cur = by_key[key]
            cur["paper"]["found_in"].append(p["source"])
            if not cur["summary"] and p["summary"]:
                cur["summary"] = p["summary"]
            # Author order comes from the first database; only these flags combine.
            for k in ("greek_corresponding", "open_access"):
                cur["paper"][k] = cur["paper"].get(k) or p["paper"].get(k)
            cur["paper"]["cited_by"] = max(cur["paper"].get("cited_by") or 0,
                                           p["paper"].get("cited_by") or 0)
    return list(by_key.values())


# ------------------------------------------------------------- DOI enrichment

def crossref_lookup(doi: str) -> dict | None:
    """Basic metadata for a DOI mentioned in a news story (title, journal, date)."""
    try:
        msg = net.get_json(f"https://api.crossref.org/works/{doi}")["message"]
    except Exception:
        return None
    date = (msg.get("published") or msg.get("issued") or {}).get("date-parts", [[None]])[0]
    return {
        "doi": doi,
        "title": clean_text((msg.get("title") or [""])[0], 300),
        "venue": (msg.get("container-title") or [""])[0],
        "date": "-".join(str(x) for x in date if x) if date and date[0] else "",
        "greek": any(is_greek_affiliation(aff.get("name", ""))
                     for a in msg.get("author", []) for aff in a.get("affiliation", [])),
    }
