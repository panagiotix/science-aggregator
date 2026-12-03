"""Offline end-to-end test: every HTTP call is answered by a fake.

Run with:  python -m unittest discover -s tests -v
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aggregator import feeds, main, net, papers, render, social  # noqa: E402
from aggregator.store import Store  # noqa: E402
from aggregator.util import canonical_url, find_dois, now_utc, parse_date  # noqa: E402

NOW = now_utc()
RFC = (NOW - timedelta(hours=3)).strftime("%a, %d %b %Y %H:%M:%S +0000")
OLD = (NOW - timedelta(days=5)).strftime("%a, %d %b %Y %H:%M:%S +0000")
ISO = (NOW - timedelta(hours=5)).isoformat()
TODAY = NOW.date().isoformat()

RSS = f"""<?xml version="1.0"?><rss version="2.0"
 xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:media="http://search.yahoo.com/mrss/">
<channel><title>Example</title>
<item><title>Ancient Aegean seafloor reveals volcanic record</title>
<link>https://news.example.org/aegean?utm_source=rss</link><pubDate>{RFC}</pubDate>
<description>&lt;p&gt;Researchers report findings in
https://doi.org/10.1234/geo.2026.001 about Santorini.&lt;/p&gt;</description>
<dc:creator>Jane Writer</dc:creator><category>Geology</category>
<media:content url="https://img.example.org/a.jpg" medium="image"/></item>
<item><title>Old story</title><link>https://news.example.org/old</link><pubDate>{OLD}</pubDate></item>
</channel></rss>""".encode()

ATOM = f"""<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<title>Atom example</title><entry><title>Quantum sensors get smaller</title>
<link rel="alternate" href="https://atom.example.org/q"/><published>{ISO}</published>
<summary type="html">A new chip-scale sensor.</summary><author><name>A. Author</name></author>
</entry></feed>""".encode()

HOMEPAGE = b"""<html><head><link rel="alternate" type="application/rss+xml"
 href="/feed.xml"></head><body>hi</body></html>"""

OPENALEX = {"results": [
    {"id": "https://openalex.org/W1", "doi": "https://doi.org/10.1234/geo.2026.001",
     "title": "Volcanic tephra layers in the Aegean Sea", "publication_date": TODAY,
     "type": "article", "cited_by_count": 2, "language": "en",
     "open_access": {"is_oa": True, "oa_url": "https://oa.example.org/w1.pdf"},
     "primary_location": {"landing_page_url": "https://journal.example.org/w1",
                          "source": {"display_name": "Journal of Volcanology"}},
     "primary_topic": {"display_name": "Volcanology", "field": {"display_name": "Earth Sciences"}},
     "abstract_inverted_index": {"We": [0], "studied": [1], "tephra": [2]},
     "authorships": [
         {"author": {"display_name": "Maria Papadopoulou"}, "is_corresponding": True,
          "countries": ["GR"], "institutions": [
              {"display_name": "National and Kapodistrian University of Athens",
               "country_code": "GR"}]},
         {"author": {"display_name": "John Smith"}, "countries": ["GB"],
          "institutions": [{"display_name": "University of Oxford", "country_code": "GB"}]}]},
    {"id": "https://openalex.org/W2", "doi": None, "title": "Huge consortium paper",
     "publication_date": TODAY, "type": "article",
     "authorships": [{"author": {"display_name": f"A{i}"}, "countries": ["GR"]}
                     for i in range(80)]},
]}

EPMC = {"resultList": {"result": [
    {"id": "PPR1", "source": "PPR", "doi": "10.1101/2026.12.01.123",
     "title": "Long COVID cohort in Thessaloniki", "firstPublicationDate": TODAY,
     "abstractText": "<h4>Background</h4>A cohort study.", "citedByCount": 0,
     "isOpenAccess": "Y", "authorList": {"author": [
         {"fullName": "Nikos Georgiou", "authorAffiliationDetailsList": {"authorAffiliation": [
             {"affiliation": "Aristotle University of Thessaloniki, Thessaloniki, Greece"}]}},
         {"fullName": "Ann Lee", "authorAffiliationDetailsList": {"authorAffiliation": [
             {"affiliation": "University of Georgia, Athens, GA, USA"}]}}]}},
    {"id": "X", "source": "MED", "title": "False positive Athens Ohio",
     "firstPublicationDate": TODAY, "authorList": {"author": [
         {"fullName": "B", "authorAffiliationDetailsList": {"authorAffiliation": [
             {"affiliation": "Ohio University, Athens, OH, USA"}]}}]}},
    # Same DOI as OpenAlex W1 -> must be merged, not duplicated.
    {"id": "M1", "source": "MED", "doi": "10.1234/geo.2026.001",
     "title": "Volcanic tephra layers in the Aegean Sea", "firstPublicationDate": TODAY,
     "authorList": {"author": [{"fullName": "Maria Papadopoulou",
         "authorAffiliationDetailsList": {"authorAffiliation": [
             {"affiliation": "Dept of Geology, University of Athens, Greece"}]}}]}},
]}}

BSKY_FEED = {"feed": [
    {"post": {"uri": "at://did:plc:abc/app.bsky.feed.post/3kxyz",
              "author": {"handle": "researcher.bsky.social", "displayName": "Dr Researcher"},
              "record": {"text": "Our new paper on Aegean tephra is out!", "createdAt": ISO,
                         "langs": ["en"], "embed": {"external": {
                             "uri": "https://news.example.org/aegean", "title": "Aegean story"}}},
              "likeCount": 12, "repostCount": 4, "replyCount": 1}},
    {"post": {"uri": "at://did:plc:zzz/app.bsky.feed.post/1", "author": {"handle": "x"},
              "record": {"text": "repost", "createdAt": ISO}}, "reason": {"$type": "repost"}},
]}

HN = {"hits": [{"url": "https://news.example.org/aegean", "points": 120, "num_comments": 45,
                "objectID": "999"}]}

CROSSREF = {"message": {"title": ["Volcanic tephra layers in the Aegean Sea"],
                        "container-title": ["Journal of Volcanology"],
                        "published": {"date-parts": [[2026, 12, 1]]},
                        "author": [{"affiliation": [{"name": "University of Athens, Greece"}]}]}}


def fake_http(url, headers):
    routes = [
        ("hn.algolia.com", json.dumps(HN).encode()),
        ("api.crossref.org", json.dumps(CROSSREF).encode()),
        ("api.openalex.org", json.dumps(OPENALEX).encode()),
        ("europepmc", json.dumps(EPMC).encode()),
        ("getAuthorFeed", json.dumps(BSKY_FEED).encode()),
        ("rss.example.org/feed.xml", RSS),
        ("rss.example.org", RSS),
        ("atom.example.org", ATOM),
        ("home.example.org/feed.xml", ATOM.replace(b"atom.example.org/q",
                                                    b"home.example.org/story")),
        ("home.example.org", HOMEPAGE),
        ("api.openalex.org", json.dumps(OPENALEX).encode()),
        ("europepmc", json.dumps(EPMC).encode()),
        ("getAuthorFeed", json.dumps(BSKY_FEED).encode()),
        ("hn.algolia.com", json.dumps(HN).encode()),
        ("api.crossref.org", json.dumps(CROSSREF).encode()),
    ]
    for key, body in routes:
        if key in url:
            return body
    raise RuntimeError(f"unexpected URL {url}")


CONFIG = {
    "site": {"title": "Test digest", "timezone": "Europe/Athens"},
    "news": {"lookback_hours": 36},
    "sources": [
        {"name": "RSS Example", "url": "https://rss.example.org"},
        {"name": "Atom Example", "url": "https://atom.example.org"},
        {"name": "Homepage only", "url": "https://home.example.org"},
    ],
    "papers": {"openalex": {"max_authors": 50}, "europepmc": {"max_authors": 50}},
    "bluesky": {"accounts": ["researcher.bsky.social"], "searches": ["έρευνα"]},
    "metrics": {"refresh_days": 3, "pause_seconds": 0},
}


class Units(unittest.TestCase):
    def test_dates(self):
        self.assertIsNotNone(parse_date("Tue, 01 Dec 2026 10:00:00 GMT"))
        self.assertIsNotNone(parse_date("2026-12-01T10:00:00Z"))
        self.assertEqual(parse_date("2026-12-01").day, 1)

    def test_canonical_and_doi(self):
        self.assertEqual(canonical_url("https://A.org/x?utm_source=a&id=3#frag"),
                         "https://a.org/x?id=3")
        self.assertEqual(find_dois("see https://doi.org/10.1038/s41586-026-01234-5."),
                         ["10.1038/s41586-026-01234-5"])

    def test_greek_affiliation(self):
        self.assertTrue(papers.is_greek_affiliation("University of Patras, Greece"))
        self.assertTrue(papers.is_greek_affiliation("Foundation for Research, Heraklion"))
        self.assertFalse(papers.is_greek_affiliation("University of Georgia, Athens, GA, USA"))

    def test_discovery(self):
        self.assertEqual(feeds.discover_feed("https://home.example.org/", HOMEPAGE),
                         "https://home.example.org/feed.xml")


class Pipeline(unittest.TestCase):
    def setUp(self):
        net._opener = fake_http
        os.environ["OPENALEX_API_KEY"] = "test"
        os.environ.pop("BSKY_HANDLE", None)
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        net._opener = None
        shutil.rmtree(self.tmp)

    def test_full_run(self):
        store = Store(self.tmp / "data")
        res = main.collect(CONFIG, store, TODAY)
        main.enrich(CONFIG, store, res["bsky"])
        items = store.load_day(TODAY)["items"]
        kinds = [i["kind"] for i in items]

        self.assertEqual(kinds.count("news"), 3)          # old RSS story filtered out
        self.assertEqual(kinds.count("social"), 1)        # repost skipped
        paper_titles = [i["title"] for i in items if i["kind"] == "paper"]
        self.assertEqual(len(paper_titles), 2, paper_titles)  # merge + consortium + Ohio filtered

        news = next(i for i in items if i["url"] == "https://news.example.org/aegean")
        self.assertEqual(news["dois"], ["10.1234/geo.2026.001"])
        self.assertEqual(news["metrics"]["hn_points"], 120)
        self.assertEqual(news["metrics"]["researcher_shares"], 1)
        self.assertTrue(news["doi_info"]["greek"])

        paper = next(i for i in items if i["kind"] == "paper" and i["dois"] == ["10.1234/geo.2026.001"])
        self.assertTrue(paper["paper"]["greek_first"])
        self.assertTrue(paper["paper"]["greek_corresponding"])
        self.assertEqual(paper["paper"]["found_in"], ["OpenAlex", "Europe PMC"])
        self.assertEqual(paper["metrics"]["news_mentions"], 1)

        # Search configured without login -> reported, not crashing.
        errors = store.load_day(TODAY)["errors"]
        self.assertTrue(any("Bluesky search skipped" in e for e in errors))

        # Second run the same day adds nothing new.
        store2 = Store(self.tmp / "data")
        store.save_seen()
        store2 = Store(self.tmp / "data")
        self.assertEqual(main.collect(CONFIG, store2, TODAY)["new"], 0)

        site = self.tmp / "site"
        render.build_site(CONFIG, store2, site)
        html = (site / "index.html").read_text("utf-8")
        self.assertIn("Greek first author", html)
        self.assertIn("HN ▲120", html)
        self.assertIn("Most circulated this week", html)
        self.assertTrue((site / "feed.xml").exists())
        self.assertTrue((site / "data" / f"{TODAY}.csv").exists())
        self.assertTrue((site / "stats.html").exists())
        import xml.etree.ElementTree as ET
        ET.fromstring((site / "feed.xml").read_bytes())  # valid XML


if __name__ == "__main__":
    unittest.main()
