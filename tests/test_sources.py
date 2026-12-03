import shutil
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from aggregator import feeds, main, net, sources_admin  # noqa: E402
from test_pipeline import ATOM, RSS  # noqa: E402

ISSUE = """### Name

Kathimerini "Science"

### Website

https://site.example.org/science/

### Feed address (optional)

_No response_

### Language

Greek

### Section / label (optional)

Επιστήμη

### Keywords (optional)

κλίμα, climate
"""


def fake(url, headers):
    if url == "https://site.example.org/science/":
        return b"<html><head></head><body>no feed link</body></html>"
    if url == "https://site.example.org/science/feed/":
        raise RuntimeError("404")
    if url == "https://site.example.org/science/rss":
        return RSS
    if url == "https://broken.example.org/rss.xml":
        raise RuntimeError("404")
    if url == "https://moved.example.org/":
        return b'<link rel="alternate" type="application/atom+xml" href="/atom">'
    if url == "https://moved.example.org/atom":
        return ATOM
    raise RuntimeError("404")


class Sources(unittest.TestCase):
    def setUp(self):
        net._opener = fake
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = self.tmp / "config.toml"
        shutil.copy(ROOT / "config.toml", self.cfg)

    def tearDown(self):
        net._opener = None
        shutil.rmtree(self.tmp)

    def test_parse_issue(self):
        src = sources_admin.parse_issue_body(ISSUE)
        self.assertEqual(src["name"], 'Kathimerini "Science"')
        self.assertEqual(src["lang"], "el")
        self.assertEqual(src["keywords"], ["κλίμα", "climate"])
        self.assertNotIn("feed", src)

    def test_common_path_and_fallback(self):
        url, entries = feeds.resolve_feed({"url": "https://site.example.org/science/"})
        self.assertEqual(url, "https://site.example.org/science/rss")
        url, _ = feeds.resolve_feed({"url": "https://moved.example.org/",
                                     "feed": "https://broken.example.org/rss.xml"})
        self.assertEqual(url, "https://moved.example.org/atom")

    def test_add_source_via_issue(self):
        import os
        os.environ["ISSUE_BODY"] = ISSUE
        rc = main.main(["add-source", "--from-issue", "--config", str(self.cfg),
                        "--report", str(self.tmp / "r.md")])
        self.assertEqual(rc, 0)
        cfg = tomllib.loads(self.cfg.read_text("utf-8"))
        added = cfg["sources"][-1]
        self.assertEqual(added["name"], 'Kathimerini "Science"')
        self.assertEqual(added["feed"], "https://site.example.org/science/rss")
        self.assertEqual(added["section"], "Επιστήμη")
        self.assertIn("papers", cfg)  # rest of the file intact
        self.assertIn("✅", (self.tmp / "r.md").read_text("utf-8"))
        # Same site again -> refused as duplicate.
        rc = main.main(["add-source", "--from-issue", "--config", str(self.cfg)])
        self.assertEqual(rc, 1)

    def test_bad_url_refused(self):
        rc = main.main(["add-source", "--name", "x", "--url", "javascript:alert(1)",
                        "--config", str(self.cfg)])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
