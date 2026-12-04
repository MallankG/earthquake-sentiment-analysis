import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend import collect, sources

START, END = collect.START, "2026-11-30T00:00:00Z"
NEWS = {"creditsUsed": 2, "data": {"news": [
    {"title": "Earthquake shakes Los Angeles", "url": "https://news.example/a", "date": "Nov 28, 2026"},
    {"title": "Aftershock near Manhattan Beach", "url": "https://news.example/b", "date": "someday"}]}}


class FirecrawlTests(unittest.TestCase):
    def test_credit_cap_and_dates(self):
        with patch.dict(os.environ, {"FIRECRAWL_API_KEY": "k", "FIRECRAWL_MAX_CREDITS": "4"}), \
             patch.object(sources, "fetch", return_value=NEWS) as fetch:
            notes = []
            records = list(sources.firecrawl_news(START, END, 1, notes))
        self.assertEqual(fetch.call_count, 2)  # third search would exceed 4 credits
        self.assertEqual(len(records), 2)  # undated results skipped
        self.assertEqual(records[0]["timestamp_basis"], "published_date")
        self.assertIn("Firecrawl stopped at its 4-credit cap", notes)
        now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        self.assertEqual(sources.loose_date("3 hours ago", now)[0], datetime(2026, 12, 1, 9, tzinfo=timezone.utc))

    def run_with_gdelt(self, gdelt_records):
        def gdelt(*args):
            yield from gdelt_records

        def firecrawl(*args):
            yield sources.row("firecrawl", "1", START, "Earthquake in Los Angeles", kind="article")

        args = SimpleNamespace(source=None, x_count=False, x_only=False, include_x=False, max_pages=1)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"FIRECRAWL_API_KEY": "k"}, clear=True), \
             patch.dict(collect.FREE, {"gdelt": gdelt}, clear=True), patch.dict(collect.RESUMABLE, {}, clear=True), \
             patch.dict(collect.FALLBACKS, {"firecrawl": ("FIRECRAWL_API_KEY", firecrawl, "gdelt")}):
            collect.run(args, START, END, Path(tmp))
            return sorted(p.name for p in (Path(tmp) / "sources").iterdir())

    def test_fallback_runs_only_when_gdelt_has_nothing(self):
        self.assertEqual(self.run_with_gdelt([]), ["firecrawl", "gdelt"])
        article = sources.row("gdelt", "1", START, "Earthquake in Los Angeles", kind="article")
        self.assertEqual(self.run_with_gdelt([article]), ["gdelt"])


if __name__ == "__main__":
    unittest.main()
