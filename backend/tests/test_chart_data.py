import json
import unittest
from unittest.mock import Mock

from backend.chart_data import baseline_label, summarize


class ChartDataTests(unittest.TestCase):
    def test_baseline_scores_only_eligible_english_responses(self):
        scorer = Mock()
        scorer.polarity_scores.return_value = {"compound": -0.05}
        row = {"source": "bluesky", "text": "It scared me.",
               "quality": {"decision": "retain"}, "metadata": {"languages": ["en-US"]}}
        self.assertEqual(baseline_label(row, scorer), "negative")
        self.assertIsNone(baseline_label({**row, "metadata": {"languages": ["fr"]}}, scorer))
        self.assertIsNone(baseline_label({**row, "quality": {"decision": "review"}}, scorer))
        self.assertIsNone(baseline_label({**row, "source": "youtube"}, scorer))
        scorer.polarity_scores.assert_called_once_with(row["text"])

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
