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

from . import checkpoint, quality, sources, x_checkpoint

ROOT = Path(__file__).resolve().parents[1]
START = "2026-11-28T17:00:00Z"
FREE = {"usgs": sources.usgs, "bluesky": sources.bluesky, "gdelt": sources.gdelt,
        "news_seed": sources.news_seeds, "google_news": sources.google_news}
OPTIONAL = {"rss": ("NEWS_FEEDS", sources.rss), "youtube": ("YOUTUBE_API_KEY", sources.youtube),
            "mastodon": ("MASTODON_INSTANCES", sources.mastodon),
            "nextdoor": ("NEXTDOOR_ACCESS_TOKEN", sources.nextdoor)}
# Sources that search by time: (hours per saved slice, search settings). Changing the settings makes the
# next run walk the whole window again with the new searches.
RESUMABLE = {"bluesky": (1, lambda: [list(sources.QUERIES), sources.BLUESKY_THREADS]),
             "gdelt": (6, lambda: sources.GDELT_QUERY)}
CHECKPOINTS = ROOT / "data" / "checkpoints.sqlite"
FALLBACKS = {"firecrawl": ("FIRECRAWL_API_KEY", sources.firecrawl_news, "gdelt")}  # name: (setting, adapter, replaces)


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
            if "language" not in record:  # pages saved before schema 0.2
                record["language"] = quality.language_code((record.get("metadata") or {}).get("language"))
                record["language_basis"] = "platform" if record["language"] else None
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
            if not record["language"]:
                record["language"] = quality.detect_language(record["text"])
                record["language_basis"] = "detected" if record["language"] else None
            record["quality"] = quality.classify(record)
            if record["quality"]["reason"] == "storm_only":
                counts["storm_only_discarded"] += 1
                continue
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
            records[key] = record
        if counts["invalid_record"] or (any(isinstance(note, str) for note in notes) and not args.x_count):
            status = "limited"
    except Exception as error:
        # Exception messages may contain credentials in request URLs.
        notes.append(type(error).__name__ + (f" {error.code}" if isinstance(error, HTTPError) else ""))
        status = "partial" if records else "failed"
    counts.update(record["quality"]["decision"] for record in records.values())
    last = max((r["created_at_utc"] for r in records.values()), default=None)
    return list(records.values()), {"notes": notes, "counts": counts, "status": status, "last_post_utc": last}


def responses(records):
    return [r for r in records if r["record_type"] in ("reply", "comment")
            and r["quality"]["decision"] != "exclude" and r["text"]]


def write_manifest(path, manifest):
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def run(args, start, end, directory):
    selected = {**FREE, **{k: fn for k, (setting, fn) in OPTIONAL.items() if sources.configured(setting)}}
    if args.source and set(args.source) & set(FALLBACKS):  # asked for by name: run it directly
        selected.update({k: FALLBACKS[k][1] for k in args.source if k in FALLBACKS})
    for name, (hours, settings) in RESUMABLE.items():
        if name in selected:
            def resumable(start, end, cap, notes, name=name, hours=hours, settings=settings(), adapter=selected[name]):
                return checkpoint.collect(name, adapter, hours, start, end, cap, notes, CHECKPOINTS, settings)
            selected[name] = resumable
    if args.source:
        selected = {k: selected[k] for k in args.source}
    demo = getattr(args, "x_demo", False)
    if args.x_only or args.x_count or demo:
        selected = {}
    if args.include_x or args.x_only or args.x_count or demo:
        ledger = ROOT / "data" / "x-spend.sqlite"
        ledger.parent.mkdir(exist_ok=True)
        archive = date(start) <= date(sources.now()) - timedelta(days=7)
        def collect_x(start, end, cap, notes):
            if args.x_count:
                return sources.x_posts(start, end, cap, notes, ledger, archive, counts=True)
            if demo:
                return sources.x_posts(start, end, 1, notes, ledger, archive=True, page_size=10)
            return x_checkpoint.collect(start, end, cap, notes, ledger)
        selected["x"] = collect_x
    results, coverage = {}, {}
    bounds = {"start_inclusive": start, "end_exclusive": end}

    def finish(name, records, report):
        results[name] = records
        coverage[name] = report
        report["folder"] = f"sources/{name}"
        folder = directory / report["folder"]
        folder.mkdir(parents=True)
        replies = responses(records)
        write_jsonl(folder / "records.jsonl", records)
        write_jsonl(folder / "responses.jsonl", replies)
        write_manifest(folder / "manifest.json", {**bounds, "source": name, **report,
                       "record_count": len(records), "response_candidates": len(replies),
                       "last_post_utc": report["last_post_utc"]})
        print(f"{name}: {report['status']} ({len(records)} saved, {len(replies)} responses) → {report['folder']}",
              flush=True)

    print("Collecting in parallel: " + ", ".join(selected), flush=True)
    with ThreadPoolExecutor(max_workers=max(1, len(selected))) as pool:
        pending = {pool.submit(collect_source, name, collect, args, start, end): name
                   for name, collect in selected.items()}
        for future in as_completed(pending):
            finish(pending[future], *future.result())
    for name, (setting, adapter, replaces) in FALLBACKS.items():
        weak = replaces in results and (not results[replaces] or coverage[replaces]["status"] in ("failed", "partial"))
        if name not in selected and weak and sources.configured(setting):
            print(f"{replaces} came back {coverage[replaces]['status']} with {len(results[replaces])} records; "
                  f"trying {name} as a fallback", flush=True)
            selected[name] = adapter
            finish(name, *collect_source(name, adapter, args, start, end))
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


def load_env():
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.startswith("#") and value.strip():
                os.environ.setdefault(key.strip(), value.strip())


def main():
    load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--max-pages", type=int, default=12)
    parser.add_argument("--source", action="append", choices=[*FREE, *OPTIONAL, *FALLBACKS])
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--include-x", action="store_true")
    flags.add_argument("--x-only", action="store_true")
    flags.add_argument("--x-count", action="store_true")
    flags.add_argument("--x-demo", action="store_true", help="Try one archive page of 10 posts without updating the checkpoint")
    flags.add_argument("--x-status", action="store_true", help="Show saved X progress without calling the API")
    parser.add_argument("--evaluate", type=Path, help="Score a completed audit JSONL file")
    parser.add_argument("--publish", action="store_true",
                        help="After the run, push the refreshed dashboard data to GitHub (Streamlit Cloud redeploys)")
    parser.add_argument("--upload", action="store_true", help="After the run, copy data/latest to Google Drive")
    parser.add_argument("--no-sentiment", action="store_true", help="Refresh the dashboard without model scoring")
    args = parser.parse_args()
    ledger = ROOT / "data" / "x-spend.sqlite"
    if not quality.py3langid:
        print("Language detection is off. Install it with: python3 -m pip install -r backend/requirements.txt", flush=True)
    if args.x_status:
        saved = x_checkpoint.progress(ledger)
        print(json.dumps(x_checkpoint.report(saved), indent=2) if saved else "No saved X collection yet.")
        return 0
    if args.evaluate:
        with args.evaluate.open(encoding="utf-8") as handle:
            print(json.dumps(quality.evaluate(json.loads(line) for line in handle if line.strip()), indent=2))
        return 0
    if args.max_pages < 1:
        parser.error("--max-pages must be positive")
    if any((args.x_only, args.x_count, args.include_x, args.x_demo)) and not os.getenv("X_BEARER_TOKEN"):
        parser.error("X_BEARER_TOKEN is required to enable X")
    for name in args.source or ():
        setting = (OPTIONAL.get(name) or FALLBACKS.get(name) or (None,))[0]
        if setting and not sources.configured(setting):
            parser.error(f"{setting} is required for {name}")
    try:
        saved = x_checkpoint.progress(ledger) if args.x_only or args.include_x else None
        first = args.start or (saved["start_utc"] if saved else os.getenv("COLLECTION_START_UTC", START))
        last = args.end or os.getenv("COLLECTION_END_UTC") or sources.now()
        start, end = sources.iso(first), sources.iso(last)
        if not date(START) <= date(start) < date(end) <= date(sources.now()):
            raise ValueError
    except (ValueError, TypeError):
        parser.error("use a valid UTC time window starting Nov 28 09:00 PST or later and ending by now")
    if args.include_x or args.x_only or args.x_count or args.x_demo:
        # X timestamps accept whole seconds. Use a small buffer for recent-search ingestion.
        end = sources.iso(min(date(end), date(sources.now()) - timedelta(seconds=30))
                          .replace(microsecond=0).isoformat())
        if date(end) <= date(start) or date(start).microsecond:
            parser.error("X needs a whole-second start and a window ending at least 30 seconds behind now")
        if saved and start != saved["start_utc"]:
            parser.error(f"The saved X collection starts at {saved['start_utc']}. Leave --start off to resume it.")
        if saved and not x_checkpoint.can_extend(saved, end):
            parser.error(f"X is partway through an hour. Run once with --end {saved['end_utc']} to finish it, then rerun.")
    base = ROOT / "data" / "runs"
    base.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="la-quake-", dir=base))
    failed = run(args, start, end, directory)
    print(directory)
    if not (args.x_count or args.x_demo):
        from . import publish
        publish.finish(args.publish, args.upload, not args.no_sentiment)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
