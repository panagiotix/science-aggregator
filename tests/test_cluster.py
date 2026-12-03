import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aggregator import cluster, social  # noqa: E402


def news(i, source, title, summary="", dois=()):
    return {"id": str(i), "kind": "news", "source": source, "title": title,
            "summary": summary, "dois": list(dois)}


class Clusters(unittest.TestCase):
    def test_same_story_different_outlets(self):
        items = [
            news(1, "Science News", "Webb telescope spots water vapour on rocky exoplanet TRAPPIST-1b",
                 "Astronomers using the James Webb Space Telescope detected water vapour in the atmosphere"),
            news(2, "Futurism", "James Webb finds water vapour around rocky exoplanet TRAPPIST-1b",
                 "The James Webb Space Telescope has detected signs of water vapour on a rocky world"),
            news(3, "Quanta", "Why exoplanet atmospheres are so hard to read",
                 "Telescope observations of rocky planets keep producing ambiguous signals"),
            news(4, "Undark", "Ocean warming record broken", "", ["10.1/x"]),
            news(5, "Aeon", "A different headline entirely", "", ["10.1/x"]),
        ]
        groups = cluster.cluster(items)
        sizes = sorted(len(g) for g in groups.values())
        self.assertEqual(sizes, [1, 2, 2])
        lone = [g for g in groups.values() if len(g) == 1][0]
        self.assertEqual(lone[0]["source"], "Quanta")  # same topic, different story

    def test_same_outlet_not_merged(self):
        items = [news(1, "A", "Big quake hits Crete coast tonight"),
                 news(2, "A", "Big quake hits Crete coast tonight")]
        self.assertEqual(len(cluster.cluster(items)), 2)

    def test_score_dampened(self):
        self.assertGreater(social.buzz_score({"outlets": 3}), social.buzz_score({"hn_points": 50}))
        self.assertEqual(social.buzz_score({}), 0)


if __name__ == "__main__":
    unittest.main()
