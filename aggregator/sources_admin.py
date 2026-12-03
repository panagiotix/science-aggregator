"""Adding and checking news sources.

Used by:
  python -m aggregator add-source --name "X" --url https://...   (terminal)
  python -m aggregator add-source --from-issue                    (GitHub issue form)
  python -m aggregator check                                      (test every source)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import feeds

FIELD_MAP = {"name": "name", "website": "url", "url": "url",
             "feed address (optional)": "feed", "feed": "feed",
             "language": "lang", "section / label (optional)": "section",
             "section": "section", "keywords (optional)": "keywords",
             "keywords": "keywords"}
LANGS = {"english": "en", "french": "fr", "greek": "el", "german": "de",
         "spanish": "es", "italian": "it", "other": ""}


def parse_issue_body(body: str) -> dict:
    """Read the answers of the 'Add a source' issue form (### Heading / value blocks)."""
    src: dict = {}
    for block in re.split(r"^###\s+", body or "", flags=re.M)[1:]:
        head, _, value = block.partition("\n")
        key = FIELD_MAP.get(head.strip().lower())
        value = value.strip()
        if not key or not value or value == "_No response_":
            continue
        if key == "lang":
            value = LANGS.get(value.lower(), value.lower()[:2])
        if key == "keywords":
            value = [k.strip() for k in value.split(",") if k.strip()]
        src[key] = value
    return src


def validate(src: dict) -> None:
    if not src.get("name"):
        raise ValueError("the source needs a name")
    for k in ("url", "feed"):
        v = src.get(k)
        if k == "url" and not v:
            raise ValueError("the source needs a website address")
        if v and not re.match(r"^https?://[^\s\"']+$", v):
            raise ValueError(f"'{v}' is not a valid web address")
    if len(src["name"]) > 120:
        raise ValueError("name too long")


def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # JSON strings are valid TOML basic strings


def existing_sources(config_text: str) -> list[tuple[str, str]]:
    import tomllib
    cfg = tomllib.loads(config_text)
    return [(s.get("name", ""), s.get("url", "")) for s in cfg.get("sources", [])]


def append_source(config_path: Path, src: dict) -> None:
    text = config_path.read_text("utf-8")
    norm = lambda u: u.lower().rstrip("/").replace("http://", "https://").replace("://www.", "://")
    for name, url in existing_sources(text):
        if name.lower() == src["name"].lower() or norm(url) == norm(src["url"]):
            raise ValueError(f"already in the list as “{name}” ({url})")
    lines = ["", "[[sources]]", f"name = {_toml_str(src['name'])}", f"url  = {_toml_str(src['url'])}"]
    if src.get("feed"):
        lines.append(f"feed = {_toml_str(src['feed'])}")
    if src.get("lang"):
        lines.append(f"lang = {_toml_str(src['lang'])}")
    if src.get("section"):
        lines.append(f"section = {_toml_str(src['section'])}")
    if src.get("keywords"):
        lines.append("keywords = [" + ", ".join(_toml_str(k) for k in src["keywords"]) + "]")
    block = "\n".join(lines) + "\n"

    marker = "# ---- end of news sources ----"
    if marker in text:
        text = text.replace(marker, block.lstrip("\n") + "\n" + marker, 1)
    else:
        text = text.rstrip("\n") + "\n" + block
    # Make sure the result is still valid before saving.
    import tomllib
    tomllib.loads(text)
    config_path.write_text(text, "utf-8")


def check_source(src: dict) -> dict:
    try:
        feed_url, entries = feeds.resolve_feed(src)
        latest = max((e["published"] for e in entries if e["published"]), default=None)
        return {"ok": True, "feed": feed_url, "entries": len(entries),
                "latest": latest.date().isoformat() if latest else "?",
                "example": entries[0]["title"] if entries else ""}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def report_markdown(src: dict, res: dict, added: bool) -> str:
    if added and res.get("ok"):
        return (f"✅ **{src['name']}** was added.\n\n"
                f"- Feed: {res['feed']}\n- Items in feed: {res['entries']} "
                f"(latest {res['latest']})\n- Example: “{res['example']}”\n\n"
                "It will appear in tomorrow's digest (or run the workflow now).")
    msg = f"❌ **{src.get('name', 'Source')}** was not added: {res.get('error')}"
    if "feed" not in str(res.get("error", "")):
        return msg
    return (msg + "\n\n"
            "If you know the site's RSS feed address, open a new request and put it in "
            "“Feed address”. Some sites offer no feed at all and cannot be followed this way.")
