"""Collect the November 28 LA earthquake corpus. Run with python -m backend.collect."""

import argparse
import json
import os
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError

from . import quality, sources

ROOT = Path(__file__).resolve().parents[1]
START = "2026-11-28T17:00:00Z"
FREE = {"usgs": sources.usgs, "bluesky": sources.bluesky, "gdelt": sources.gdelt,
        "news_seed": sources.news_seeds}
OPTIONAL = {"rss": ("NEWS_FEEDS", sources.rss), "youtube": ("YOUTUBE_VIDEO_IDS", sources.youtube),
            "mastodon": ("MASTODON_INSTANCES", sources.mastodon)}


def date(value):
    return datetime.fromisoformat(sources.iso(value).replace("Z", "+00:00"))


def write_jsonl(path, records):
    with path.open("x", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def collect_source(name, collect, args, start, end):
    """Validate one source in isolation so other collectors can run independently."""
    records, notes, counts = {}, [], Counter()
    status = "ok"
    first, last = date(start), date(end)
    try:
        for record in collect(start, end, args.max_pages, notes):
            counts["returned"] += 1
            try:
                quality.validate(record)
                created = date(record["created_at_utc"])
            except (ValueError, KeyError, TypeError):
                counts["invalid_record"] += 1
                continue
            if not first <= created < last:
                counts["outside_window"] += 1
                continue
            record["text"] = quality.normalize(record["text"], name == "mastodon")
            key = record["record_id"]
            query = record.pop("query")
            if key in records:
                counts["duplicate_id"] += 1
                existing = records[key]
                if query not in existing["queries"]:
                    existing["queries"].append(query)
                if record["context"] and not existing["context"]:
                    existing["context"] = record["context"]
                    existing["quality"] = quality.classify(existing)
                continue
            record["queries"] = [query]
            record["quality"] = quality.classify(record)
            records[key] = record
        if counts["invalid_record"] or (notes and not args.x_count):
            status = "limited"
    except Exception as error:
        # Exception messages may contain credentials in request URLs.
        notes.append(type(error).__name__ + (f" {error.code}" if isinstance(error, HTTPError) else ""))
        status = "partial" if records else "failed"
    counts.update(record["quality"]["decision"] for record in records.values())
    return list(records.values()), {"notes": notes, "counts": counts, "status": status}


def responses(records):
    return [r for r in records if r["record_type"] in ("reply", "comment")
            and r["quality"]["decision"] != "exclude" and r["text"]]


def write_manifest(path, manifest):
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def run(args, start, end, directory):
    selected = {**FREE, **{k: fn for k, (setting, fn) in OPTIONAL.items() if sources.configured(setting)}}
    if args.source:
        selected = {k: selected[k] for k in args.source}
    if args.x_only or args.x_count:
        selected = {}
    if args.include_x or args.x_only or args.x_count:
        ledger = ROOT / "data" / "x-spend.sqlite"
        ledger.parent.mkdir(exist_ok=True)
        archive = date(start) <= date(sources.now()) - timedelta(days=7)
        def collect_x(start, end, cap, notes):
            return sources.x_posts(start, end, cap, notes, ledger, archive, args.x_count)
        selected["x"] = collect_x
    results, coverage = {}, {}
    bounds = {"start_inclusive": start, "end_exclusive": end}
    print("Collecting in parallel: " + ", ".join(selected), flush=True)
    with ThreadPoolExecutor(max_workers=max(1, len(selected))) as pool:
        pending = {pool.submit(collect_source, name, collect, args, start, end): name
                   for name, collect in selected.items()}
        for future in as_completed(pending):
            name = pending[future]
            records, report = future.result()
            results[name] = records
            coverage[name] = report
            report["folder"] = f"sources/{name}"
            folder = directory / report["folder"]
            folder.mkdir(parents=True)
            replies = responses(records)
            write_jsonl(folder / "records.jsonl", records)
            write_jsonl(folder / "responses.jsonl", replies)
            write_manifest(folder / "manifest.json", {**bounds, "source": name, **report,
                           "record_count": len(records), "response_candidates": len(replies)})
            print(f"{name}: {report['status']} ({len(records)} saved, {len(replies)} responses) → {report['folder']}",
                  flush=True)
    ordered = sorted((r for name in selected for r in results[name]),
                     key=lambda r: (date(r["created_at_utc"]), r["record_id"]))
    quality.tag_duplicates(ordered)
    write_jsonl(directory / "records.jsonl", ordered)
    replies = responses(ordered)
    write_jsonl(directory / "responses.jsonl", replies)
    write_jsonl(directory / "audit.jsonl", quality.audit_sample(ordered))
    manifest = {**bounds, "sources": {name: coverage[name] for name in selected},
                "record_count": len(ordered), "response_candidates": len(replies),
                "created_at_utc": sources.now(),
                "max_pages": args.max_pages, "x_count_only": args.x_count}
    write_manifest(directory / "manifest.json", manifest)
    return any(info["status"] in ("failed", "partial") for info in coverage.values())


def main():
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.startswith("#") and value.strip():
                os.environ.setdefault(key.strip(), value.strip())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default=os.getenv("COLLECTION_START_UTC", START))
    parser.add_argument("--end", default=os.getenv("COLLECTION_END_UTC"))
    parser.add_argument("--max-pages", type=int, default=12)
    parser.add_argument("--source", action="append", choices=[*FREE, *OPTIONAL])
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--include-x", action="store_true")
    flags.add_argument("--x-only", action="store_true")
    flags.add_argument("--x-count", action="store_true")
    parser.add_argument("--evaluate", type=Path, help="Score a completed audit JSONL file")
    args = parser.parse_args()
    if args.evaluate:
        with args.evaluate.open(encoding="utf-8") as handle:
            print(json.dumps(quality.evaluate(json.loads(line) for line in handle if line.strip()), indent=2))
        return 0
    if args.max_pages < 1:
        parser.error("--max-pages must be positive")
    if any((args.x_only, args.x_count, args.include_x)) and not os.getenv("X_BEARER_TOKEN"):
        parser.error("X_BEARER_TOKEN is required to enable X")
    for name in args.source or ():
        if name in OPTIONAL and not sources.configured(OPTIONAL[name][0]):
            parser.error(f"{OPTIONAL[name][0]} is required for {name}")
    try:
        start, end = sources.iso(args.start), sources.iso(args.end) if args.end else sources.now()
        if not date(START) <= date(start) < date(end) <= date(sources.now()):
            raise ValueError
    except (ValueError, TypeError):
        parser.error("use a valid UTC time window starting Nov 28 09:00 PST or later and ending by now")
    if args.include_x or args.x_only or args.x_count:
        # X timestamps accept whole seconds. Use a small buffer for recent-search ingestion.
        end = sources.iso(min(date(end), date(sources.now()) - timedelta(seconds=30))
                          .replace(microsecond=0).isoformat())
        if date(end) <= date(start) or date(start).microsecond:
            parser.error("X needs a whole-second start and a window ending at least 30 seconds behind now")
    base = ROOT / "data" / "runs"
    base.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="la-quake-", dir=base))
    failed = run(args, start, end, directory)
    print(directory)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
