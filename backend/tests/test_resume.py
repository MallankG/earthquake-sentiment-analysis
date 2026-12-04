import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import checkpoint, quality, sources

START = "2026-11-28T17:00:00Z"


class ResumeTests(unittest.TestCase):
    def test_rerun_starts_at_last_settled_slice_and_returns_all_saved_records(self):
        calls = []

        def adapter(start, end, cap, notes):
            calls.append((start, end))
            yield sources.row("bluesky", start, start, "Earthquake in Los Angeles", language="en-US")

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(sources, "now", return_value="2026-11-29T00:00:00Z"):
            store = Path(tmp) / "checkpoints.sqlite"
            first = list(checkpoint.collect("bluesky", adapter, 1, START, "2026-11-28T19:00:00Z", 1, [], store))
            self.assertEqual(len(first), 2)
            calls.clear()
            notes = []
            second = list(checkpoint.collect("bluesky", adapter, 1, START, "2026-11-28T20:00:00Z", 1, notes, store))
        self.assertEqual(calls, [("2026-11-28T19:00:00Z", "2026-11-28T20:00:00Z")])
        self.assertEqual(len(second), 3)
        state = notes[-1]["checkpoint"]
        self.assertEqual(state["covered_until_utc"], "2026-11-28T20:00:00Z")
        self.assertEqual(state["last_post_utc"], "2026-11-28T19:00:00Z")
        self.assertEqual(second[0]["language"], "en")

    def test_unsettled_newest_slice_is_fetched_again(self):
        def adapter(start, end, cap, notes):
            return iter(())

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(sources, "now", return_value="2026-11-28T18:05:00Z"):
            store = Path(tmp) / "checkpoints.sqlite"
            notes = []
            list(checkpoint.collect("gdelt", adapter, 1, START, "2026-11-28T18:05:00Z", 1, notes, store))
        self.assertEqual(notes[-1]["checkpoint"]["covered_until_utc"], "2026-11-28T17:00:00Z")

    def test_every_capped_slice_is_reported(self):
        def adapter(start, end, cap, notes):
            if "Bluesky thread cap reached" not in notes:
                notes.append("Bluesky thread cap reached")
            return iter(())

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(sources, "now", return_value="2026-11-29T00:00:00Z"):
            notes = []
            list(checkpoint.collect("bluesky", adapter, 1, START, "2026-11-28T19:00:00Z", 1, notes,
                                    Path(tmp) / "checkpoints.sqlite"))
        self.assertEqual(len(notes[-1]["checkpoint"]["capped_slices"]), 2)

    def test_changed_searches_walk_the_window_again_and_keep_saved_records(self):
        calls = []

        def adapter(start, end, cap, notes):
            calls.append(start)
            yield sources.row("bluesky", f"{len(calls)}", start, "Earthquake in Los Angeles")

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(sources, "now", return_value="2026-11-29T00:00:00Z"):
            store = Path(tmp) / "checkpoints.sqlite"
            end = "2026-11-28T19:00:00Z"
            list(checkpoint.collect("bluesky", adapter, 1, START, end, 1, [], store, ["q1"]))
            list(checkpoint.collect("bluesky", adapter, 1, START, end, 1, [], store, ["q1"]))
            self.assertEqual(len(calls), 2)  # same searches: nothing to redo
            notes = []
            records = list(checkpoint.collect("bluesky", adapter, 1, START, end, 1, notes, store, ["q1", "q2"]))
        self.assertEqual(len(calls), 4)
        self.assertEqual(len(records), 4)
        self.assertIn("search settings changed", notes[0])

    def test_language_codes(self):
        self.assertEqual([quality.language_code(t) for t in ("en-US", "ES", "und", "qme", None, "zh_Hant")],
                         ["en", "es", None, None, None, "zh"])


if __name__ == "__main__":
    unittest.main()
