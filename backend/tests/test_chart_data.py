import json
import unittest

from backend.chart_data import summarize


class ChartDataTests(unittest.TestCase):
    def test_export_contains_only_accepted_aggregates(self):
        row = {"source": "bluesky", "record_type": "reply", "record_id": "private-post-id",
               "created_at_utc": "2026-11-29T01:30:29Z", "text": "private response text",
               "quality": {"decision": "review"}}
        excluded = {**row, "record_id": "excluded", "quality": {"decision": "exclude"}}
        manifest = {"start_inclusive": "2026-11-28T17:00:00Z", "end_exclusive": "2026-11-30T01:00:00Z",
                    "sources": {"bluesky": {"status": "limited", "notes": ["private note"]}}}
        data = summarize([row, row, excluded], manifest,
                         {"private-post-id": "negative", "excluded": "positive"})
        self.assertEqual(data["daily"], [{"day": "2026-11-28", "source": "bluesky", "responses": 1}])
        self.assertEqual(data["sentiment"], [{"label": "negative", "responses": 1}])
        self.assertNotIn("private", json.dumps(data))
