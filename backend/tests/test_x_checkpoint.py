import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import sources, x_checkpoint

START = "2026-11-28T17:00:00Z"
NEXT = "2026-11-28T18:00:00Z"
END = "2026-11-28T19:00:00Z"


def response(ids, stamp=START, token=None):
    data = [{"id": str(i), "created_at": stamp, "text": "Earthquake in Los Angeles"} for i in ids]
    return {"data": data, "meta": {"result_count": len(data), "next_token": token}}


class XCheckpointTests(unittest.TestCase):
    def test_decimal_budget_and_query_scopes(self):
        self.assertEqual(sources.x_budget_millidollars("99.95"), 99_950)
        for invalid in ("0", "99.951", "451", "NaN"):
            with self.assertRaises(ValueError):
                sources.x_budget_millidollars(invalid)
        with patch.dict(os.environ, {}, clear=True):
            hybrid = sources.x_query()
        with patch.dict(os.environ, {"X_SEARCH_SCOPE": "geographic"}):
            geographic = sources.x_query()
        self.assertIn("bounding_box:", hybrid)
        self.assertIn("ci41581136", hybrid)
        self.assertLessEqual(len(hybrid), 512)
        self.assertIn("bounding_box:", geographic)
        self.assertNotIn("earthquake", geographic)

    def test_geography_only_candidates_without_earthquake_evidence_are_not_saved(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"X_BEARER_TOKEN": "test", "X_SEARCH_SCOPE": "geographic",
                                     "X_SPEND_CAP_USD": "99.95", "X_MEDIA_PAGE_RESERVE_MILLIDOLLARS": "0"}), \
             patch.object(sources, "fetch") as fetch:
            ledger = Path(tmp) / "ledger.sqlite"
            page = response([1, 2, 3])
            page["data"][1]["text"] = "Lunch in Manhattan Beach"
            page["data"][2]["text"] = "Did anyone else feel that?"
            fetch.return_value = page
            rows = list(x_checkpoint.collect(START, NEXT, 1, [], ledger))
        self.assertEqual([r["native_id"] for r in rows], ["1", "3"])
        self.assertEqual(fetch.call_args.args[1]["query"], sources.X_QUERIES["geographic"])

    def test_top_up_resumes_middle_of_oldest_hour_and_exports_all_saved_posts(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"X_SPEND_CAP_USD": "1", "X_BEARER_TOKEN": "test",
                                     "X_MEDIA_PAGE_RESERVE_MILLIDOLLARS": "0"}), \
             patch.object(sources, "fetch", side_effect=[
                 response(range(100), token="page-2"),
                 response(range(100, 200), token="page-3"),
                 response([200]),
                 response([201], stamp=NEXT),
             ]) as fetch:
            ledger = Path(tmp) / "ledger.sqlite"
            notes = []
            self.assertEqual(len(list(x_checkpoint.collect(START, END, 10, notes, ledger))), 200)
            state = x_checkpoint.progress(ledger)
            self.assertEqual(state["covered_until_utc"], START)
            self.assertEqual(state["next_token"], "page-3")
            self.assertIn("spend cap", state["stop_reason"])
            self.assertEqual(fetch.call_count, 2)
            os.environ["X_SPEND_CAP_USD"] = "2"
            rows = list(x_checkpoint.collect(START, END, 10, [], ledger))
            self.assertEqual(len(rows), 202)
            self.assertEqual(fetch.call_args_list[2].args[1]["next_token"], "page-3")
            self.assertEqual(fetch.call_args_list[3].args[1]["start_time"], NEXT)
            self.assertTrue(x_checkpoint.report(x_checkpoint.progress(ledger))["complete"])
            self.assertEqual(len(list(x_checkpoint.collect(START, END, 10, [], ledger))), 202)
            self.assertEqual(fetch.call_count, 4)
            extended_end = "2026-11-28T19:15:00Z"
            fetch.side_effect = [response([202], stamp=END)]
            self.assertEqual(len(list(x_checkpoint.collect(START, extended_end, 10, [], ledger))), 203)
            self.assertEqual(fetch.call_args.args[1]["start_time"], END)
            self.assertEqual(fetch.call_args.args[1]["end_time"], extended_end)

    def test_failed_page_keeps_the_token_and_saved_records(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"X_BEARER_TOKEN": "test", "X_MEDIA_PAGE_RESERVE_MILLIDOLLARS": "0"}), \
             patch.object(sources, "fetch", side_effect=[response([1], token="page-2"), TimeoutError]):
            ledger = Path(tmp) / "ledger.sqlite"
            records = x_checkpoint.collect(START, END, 4, [], ledger)
            self.assertEqual(next(records)["native_id"], "1")
            with self.assertRaises(TimeoutError):
                next(records)
            self.assertEqual(x_checkpoint.progress(ledger)["next_token"], "page-2")
