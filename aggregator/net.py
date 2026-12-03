"""Small HTTP helpers built on urllib (no external dependencies)."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CONTACT = os.environ.get("CONTACT_EMAIL", "")
# Some sites refuse requests without a browser-style prefix; the rest identifies the tool.
USER_AGENT = "Mozilla/5.0 (compatible; ScienceAggregator/1.0; journalism research tool{})".format(
    f"; mailto:{CONTACT}" if CONTACT else ""
)

# Tests replace this with a fake to run offline.
_opener = None


def _build_url(url: str, params: dict | None) -> str:
    if not params:
        return url
    clean = {k: v for k, v in params.items() if v is not None and v != ""}
    sep = "&" if "?" in url else "?"
    return url + sep + urllib.parse.urlencode(clean)


def get(url: str, params: dict | None = None, headers: dict | None = None,
        timeout: int = 30, retries: int = 2) -> bytes:
    full = _build_url(url, params)
    if _opener is not None:
        return _opener(full, headers or {})
    hdrs = {"User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, "
                      "text/xml, application/json, text/html;q=0.9, */*;q=0.8"}
    hdrs.update(headers or {})
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(full, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last_err = e
            # Retry only on rate limits and server errors.
            if e.code not in (429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last_err}")


def get_json(url: str, params: dict | None = None, headers: dict | None = None, **kw):
    hdrs = {"Accept": "application/json"}
    hdrs.update(headers or {})
    return json.loads(get(url, params, hdrs, **kw).decode("utf-8"))


def post_json(url: str, payload: dict, headers: dict | None = None, timeout: int = 30):
    if _opener is not None:
        return json.loads(_opener(url, {"__post__": json.dumps(payload)}).decode("utf-8"))
    hdrs = {"User-Agent": USER_AGENT, "Content-Type": "application/json",
            "Accept": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers=hdrs, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))
