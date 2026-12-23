import json
import unittest
from unittest.mock import Mock

from backend.chart_data import baseline, score, summarize


class ChartDataTests(unittest.TestCase):
    def test_model_scores_only_eligible_supported_language_responses(self):
        model = Mock(side_effect=lambda texts: [{"label": "Negative", "score": 0.91234}] * len(texts))
        row = {"source": "bluesky", "record_type": "reply", "record_id": "a", "text": "Me asustó.",
               "quality": {"decision": "retain"}, "language": "es"}
        skipped = [{**row, "record_id": "zh", "language": "zh"}, {**row, "record_id": "none", "language": None},
                   {**row, "record_id": "rev", "quality": {"decision": "review"}},
                   {**row, "record_id": "dup", "duplicate_of": "a"}]
        comment = {**row, "record_id": "yt", "source": "youtube", "record_type": "comment", "text": "Qué miedo."}
        post = {**row, "record_id": "post", "record_type": "post", "text": "Temblor fuerte."}
        news = {**row, "record_id": "news", "source": "gdelt", "record_type": "article", "text": "Sismo en LA."}
        scored = {"label": "negative", "confidence": 0.9123}
        self.assertEqual(score([row, post, news, comment, *skipped], model),
                         {"a": scored, "post": scored, "news": scored, "yt": scored})
        model.assert_called_once_with(["Me asustó.", "Temblor fuerte.", "Sismo en LA.", "Qué miedo."])

    def test_felt_zip_rows_export_without_entering_event_list(self):
        felt = {"source": "usgs", "record_type": "felt_report_zip", "record_id": "usgs:dyfi-zip:90266",
                "created_at_utc": "2026-11-30T00:00:00Z", "text": "", "quality": {"decision": "retain"},
                "metadata": {"zip": "90266", "cdi": 6, "responses": 812, "distance_km": 4,
                             "coordinates": [-118.4, 33.88]}}
        manifest = {"start_inclusive": "2026-11-28T17:00:00Z", "end_exclusive": "2026-12-01T00:00:00Z",
                    "sources": {}}
        data = summarize([felt], manifest, {})
        self.assertEqual(data["events"], [])
        self.assertEqual(data["felt_zip"], [{"zip": "90266", "cdi": 6, "responses": 812, "distance_km": 4,
                                             "longitude": -118.4, "latitude": 33.88}])

    def test_export_contains_only_accepted_aggregates(self):
        row = {"source": "bluesky", "record_type": "reply", "record_id": "private-post-id",
               "created_at_utc": "2026-11-29T01:30:29Z", "text": "private response text",
               "quality": {"decision": "review"}}
        excluded = {**row, "record_id": "excluded", "quality": {"decision": "exclude"}}
        manifest = {"start_inclusive": "2026-11-28T17:00:00Z", "end_exclusive": "2026-11-30T01:00:00Z",
                    "sources": {"bluesky": {"status": "limited", "notes": ["private note"]}}}
        post = {**row, "record_id": "private-root", "record_type": "post"}
        data = summarize([row, row, excluded, post], manifest,
                         {"private-post-id": "negative", "excluded": "positive"})
        self.assertEqual(data["daily"], [{"day": "2026-11-28", "source": "bluesky", "kind": "post", "responses": 1},
                                         {"day": "2026-11-28", "source": "bluesky", "kind": "reply", "responses": 1}])
        self.assertEqual(data["sentiment"], [{"label": "negative", "responses": 1}])
        self.assertNotIn("private", json.dumps(data))


    def test_baseline_splits_news_from_social_and_skips_duplicates(self):
        rows = [{"source": "bluesky", "record_id": "b"}, {"source": "gdelt", "record_id": "g"},
                {"source": "x", "record_id": "d", "duplicate_of": "b"}]
        manifest = {"start_inclusive": "2026-11-27T17:00:00Z", "end_exclusive": "2026-11-28T17:00:00Z"}
        data = baseline(rows, manifest, {"b": "positive", "g": "negative", "d": "negative"})
        self.assertEqual(data["counts"], [{"group": "news", "records": 1}, {"group": "social", "records": 1}])
        self.assertEqual(data["sentiment"], [{"group": "news", "label": "negative", "responses": 1},
                                             {"group": "social", "label": "positive", "responses": 1}])
