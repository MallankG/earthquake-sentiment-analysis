import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import analysis


def post(record_id, text, decision="retain", **extra):
    return {"source": "bluesky", "record_type": "post", "record_id": record_id, "text": text, "language": "en",
            "created_at_utc": "2026-11-28T19:00:00Z", "quality": {"decision": decision, "reason": "x"}, **extra}


class AnalysisTests(unittest.TestCase):
    def test_relevance_sorts_review_queue_and_caches(self):
        rows = [post("a", "felt it!", "review"), post("b", "Dodgers win", "review"), post("c", "kept")]
        verdicts = {"felt it!": analysis.RELEVANCE_LABELS[0], "Dodgers win": analysis.RELEVANCE_LABELS[2]}
        calls = []

        def fake(folder, name, model, records, run):
            calls.append([r["record_id"] for r in records])
            return {r["record_id"]: {"label": verdicts[r["text"]], "score": .9} for r in records}

        with tempfile.TemporaryDirectory() as folder, patch.object(analysis, "cached", fake):
            counts = analysis.relevance(Path(folder), rows)
        self.assertEqual(calls, [["a", "b"]])
        self.assertEqual([r["quality"]["decision"] for r in rows], ["retain", "exclude", "retain"])
        self.assertEqual(rows[0]["quality"]["rules_decision"], "review")
        self.assertEqual(counts, {("bluesky", "relevant"): 1, ("bluesky", "not relevant"): 1})

    def test_summary_counts_emotions_topics_and_hours(self):
        rows = [post("a", "Felt the shaking, any aftershock?"), post("b", "LAX runway closed"),
                post("c", "ignored", "exclude"), post("d", "dup", duplicate_of="a")]
        data = analysis.summarize(rows, {"a": "negative", "b": "neutral"}, {"a": "fear", "b": "anger"}, {})
        self.assertEqual(data["emotion"], [{"label": "anger", "responses": 1}, {"label": "fear", "responses": 1}])
        self.assertEqual({r["topic"] for r in data["topics"]}, {"Felt shaking", "Aftershocks", "Airport and travel"})
        self.assertEqual(data["sentiment_hours"], [{"hours": 0, "label": "negative", "responses": 1},
                                                   {"hours": 0, "label": "neutral", "responses": 1}])
        stats = data["source_stats"][0]
        self.assertEqual((stats["collected"], stats["duplicates"], stats["retain"], stats["scored"]), (4, 1, 2, 2))


if __name__ == "__main__":
    unittest.main()
