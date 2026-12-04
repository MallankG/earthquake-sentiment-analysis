import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend import collect, media, quality, sources

START = collect.START
END = "2026-11-29T00:00:00Z"


class CollectionTests(unittest.TestCase):
    def test_free_run_window_dedup_claims_and_audit(self):
        def fixture(*args):
            for key, stamp, text, query in [
                ("a", START, "Earthquake in Los Angeles caused broken glass at LAX.", "q1"),
                ("a", START, "Earthquake in Los Angeles caused broken glass at LAX.", "q2"),
                ("b", START, "Manhattan Beach flood warning and rain.", "q1"),
                ("c", END, "Earthquake in Los Angeles", "q1"),
            ]:
                yield sources.row("bluesky", key, stamp, text, query=query)

        args = SimpleNamespace(source=None, x_count=False, x_only=False, include_x=False, max_pages=1)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), \
             patch.dict(collect.FREE, {"bluesky": fixture}, clear=True), \
             patch.object(sources, "x_posts") as x:
            self.assertFalse(collect.run(args, START, END, Path(tmp)))
            x.assert_not_called()
            records = [json.loads(line) for line in (Path(tmp) / "records.jsonl").read_text().splitlines()]
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0]["queries"], ["q1", "q2"])
            self.assertEqual(records[0]["quality"]["claim_status"], "needs_verification")
            self.assertEqual(records[1]["quality"]["reason"], "storm_only")
            audit = [json.loads(line) for line in (Path(tmp) / "audit.jsonl").read_text().splitlines()]
            for record in audit:
                record["human_relevance"] = "relevant" if record["record_id"].endswith(":a") else "storm_only"
            self.assertEqual(quality.evaluate(audit)["precision"], 1)

    def test_bluesky_preserves_media_and_reply(self):
        page = {"posts": [{"uri": "at://did:plc:test/app.bsky.feed.post/a",
                           "record": {"createdAt": START, "text": "felt it",
                                      "reply": {"parent": {"uri": "at://did:plc:test/app.bsky.feed.post/b"}}},
                           "embed": {"images": [{"fullsize": "https://example.com/image", "alt": "Alert"}]}}]}
        with patch.object(sources, "fetch", return_value=page):
            record = next(sources.bluesky(START, END, 1, []))
        self.assertEqual(record["url"], "https://bsky.app/profile/did:plc:test/post/a")
        self.assertEqual(record["record_type"], "reply")
        self.assertEqual(record["media"][0]["alt"], "Alert")

    def test_x_reserves_across_runs_and_before_failure(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"X_SPEND_CAP_USD": "1", "X_BEARER_TOKEN": "test"}), \
             patch.object(sources, "fetch", side_effect=TimeoutError) as request:
            ledger = Path(tmp) / "ledger.sqlite"
            for _ in range(2):
                with self.assertRaises(TimeoutError):
                    list(sources.x_posts(START, END, 1, [], ledger))
            notes = []
            self.assertEqual(list(sources.x_posts(START, END, 1, notes, ledger)), [])
            self.assertEqual(request.call_count, 2)
            self.assertIn("spend cap reached", notes[0])

    def test_mixed_and_ambiguous(self):
        self.assertEqual(quality.classify(sources.row("x", "1", START, "Flooding after the earthquake at LAX."))["mixed_weather"], True)
        self.assertEqual(quality.classify(sources.row("x", "2", START, "Earthquake in Japan"))["decision"], "review")
        self.assertIsNone(quality.evaluate([{"human_relevance": "storm_only",
                                            "quality": {"decision": "exclude"}}])["precision"])

    def test_validation_rejects_invalid_reaction(self):
        record = sources.row("bluesky", "1", START, "felt it", reactions={"likeCount": -1})
        with self.assertRaises(ValueError):
            quality.validate(record)

    def test_media_requires_record_and_rights(self):
        with patch.object(media, "urlopen") as fetch:
            with self.assertRaises(ValueError):
                media.download({"url": "https://example.com/image.jpg"}, Path("."))
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
