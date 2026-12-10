import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from backend import publish, sources


def write_source(runs, run, name, ids, stamp):
    folder = runs / run / "sources" / name
    folder.mkdir(parents=True)
    rows = [{**sources.row(name, str(i), "2026-11-29T00:00:00Z", "earthquake", "https://example.com"),
             "quality": {"decision": "retain", "reason": "match", "mixed_weather": False}} for i in ids]
    (folder / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (folder / "manifest.json").write_text(json.dumps({"start_inclusive": "2026-11-28T17:00:00Z",
                                                      "end_exclusive": "2026-12-01T00:00:00Z", "status": "ok"}))
    os.utime(folder / "manifest.json", (stamp, stamp))


class SnapshotTest(unittest.TestCase):
    def test_merges_each_source_across_runs_and_keeps_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs, out = Path(tmp) / "runs", Path(tmp) / "latest"
            now = time.time()
            write_source(runs, "old", "gdelt", [1, 2], now - 100)
            write_source(runs, "old", "usgs", [1], now - 100)
            write_source(runs, "new", "gdelt", [3], now)  # fewer than before: older records must stay
            out.mkdir()
            (out / "sentiment.jsonl").write_text('{"record_id": "x"}\n')
            manifest = publish.snapshot(runs, out)
            self.assertEqual(manifest["record_count"], 4)
            self.assertEqual(manifest["sources"]["gdelt"]["run"], "new")
            self.assertEqual(manifest["sources"]["usgs"]["run"], "old")
            self.assertTrue((out / "sentiment.jsonl").exists())
            self.assertFalse(out.with_name("latest.tmp").exists())


if __name__ == "__main__":
    unittest.main()
