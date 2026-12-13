import json
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]

class StatisticsDirectoryTests(unittest.TestCase):
    def test_directory_points_at_existing_public_datasets(self):
        doc = json.loads((ROOT / "data/statistics-directory.json").read_text())
        self.assertEqual(doc["contract"], "archive-statistics-directory-v1")
        ids = [row["id"] for row in doc["datasets"]]
        self.assertEqual(len(ids), len(set(ids)))
        for row in doc["datasets"]:
            u = urlparse(row["url"])
            self.assertEqual(u.scheme, "https")
            self.assertIn(u.hostname, ("spicychatarchive.drache.uk", "data.spicychatarchive.drache.uk"))
            self.assertFalse(u.query or u.fragment)
            if u.hostname == "spicychatarchive.drache.uk":
                self.assertTrue((ROOT / u.path.lstrip("/")).is_file(), u.path)
        lookup = doc["nameLookup"]
        self.assertEqual(lookup["buckets"], [f"{i:02x}" for i in range(64)])
        self.assertEqual(lookup["bucketCount"], 64)
        self.assertEqual(lookup["urlTemplate"], "https://data.spicychatarchive.drache.uk/indexes/name-trends/{bucket}.json")
        for page in ("name-trends/index.html", "stats/index.html"):
            self.assertIn("../data/statistics-directory.json", (ROOT / page).read_text())
