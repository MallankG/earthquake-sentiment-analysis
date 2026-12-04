"""Collect a pre-earthquake baseline: general Los Angeles posts and news from the day before the mainshock.

python -m backend.baseline [--source bluesky ...] [--max-pages 50]

Each source is saved once under data/baseline/sources/. Later runs skip sources already saved (so X is paid
for once) unless named with --source. The combined data/baseline/records.jsonl is rebuilt every run.
"""

import argparse
import json
from pathlib import Path

from . import collect, quality, sources

START, END = "2026-11-27T17:00:00Z", "2026-11-28T17:00:00Z"  # the 24 hours before the collection window
OUT = collect.ROOT / "data" / "baseline"
PLACES = ('"Los Angeles"', '"Manhattan Beach"', '"Hermosa Beach"', '"Redondo Beach"', '"El Segundo"',
          '"South Bay"', 'Torrance', 'LAX')
X_QUERY = sources.X_REGION + " -is:retweet"  # posts tagged inside LA; place-name search costs ~$46 a day


def baseline_quality(record):
    """Everything collected for the baseline is kept: it is the normal-day comparison, not quake evidence."""
    return {"decision": "retain", "reason": "baseline", "mixed_weather": False,
            "claim_status": "not_assessed", "version": "baseline-1"}


def configure():
    sources.QUERIES = PLACES + ('"Los Ángeles"',)
    sources.GDELT_QUERY = "(" + " OR ".join(PLACES) + ")"
    sources.GOOGLE_NEWS = (("en-US", "US", "US:en", PLACES), ("es-419", "US", "US:es-419", ('"Los Ángeles"',)))
    sources.MASTODON_TAGS = ("losangeles", "socal", "lacounty", "southbay", "longbeach")
    quality.classify = baseline_quality  # also lets Bluesky expand reply threads of baseline posts


def adapters():
    chosen = {"bluesky": sources.bluesky, "gdelt": sources.gdelt, "google_news": sources.google_news}
    if sources.configured("MASTODON_INSTANCES"):
        chosen["mastodon"] = sources.mastodon
    if sources.configured("X_BEARER_TOKEN"):
        ledger = collect.ROOT / "data" / "x-spend.sqlite"
        chosen["x"] = lambda start, end, cap, notes: sources.x_posts(start, end, cap, notes, ledger,
                                                                     archive=True, query=X_QUERY)
    return chosen


def main():
    collect.load_env()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", action="append", help="Collect this source again even if already saved")
    parser.add_argument("--max-pages", type=int, default=50)
    args = parser.parse_args()
    configure()
    folder = OUT / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    options = argparse.Namespace(max_pages=args.max_pages, x_count=False)
    for name, adapter in adapters().items():
        path = folder / f"{name}.jsonl"
        if path.exists() and name not in (args.source or []):
            print(f"{name}: already saved, skipping", flush=True)
            continue
        records, report = collect.collect_source(name, adapter, options, START, END)
        for record in records:
            record["period"] = "baseline"
        path.unlink(missing_ok=True)
        collect.write_jsonl(path, records)
        (folder / f"{name}.manifest.json").write_text(json.dumps(report, indent=2, default=list) + "\n")
        print(f"{name}: {report['status']} ({len(records)} saved)", flush=True)
    combined = sorted((r for p in sorted(folder.glob("*.jsonl")) for r in map(json.loads, p.open())),
                      key=lambda r: (r["created_at_utc"], r["record_id"]))
    quality.tag_duplicates(combined)
    (OUT / "records.jsonl").unlink(missing_ok=True)
    collect.write_jsonl(OUT / "records.jsonl", combined)
    collect.write_manifest(OUT / "manifest.json", {"start_inclusive": START, "end_exclusive": END,
                                                   "record_count": len(combined), "created_at_utc": sources.now()})
    print(f"Baseline: {len(combined)} records → {Path(OUT).relative_to(collect.ROOT)}", flush=True)


if __name__ == "__main__":
    main()
