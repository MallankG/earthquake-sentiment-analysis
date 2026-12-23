"""After a run: combine every source's newest results, refresh the dashboard, optionally push it.

python -m backend.publish [--publish] [--no-sentiment]
"""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from . import analysis, chart_data, collect, quality, sources

ROOT = collect.ROOT
RUNS = ROOT / "data" / "runs"
LATEST = ROOT / "data" / "latest"
DASHBOARD = ROOT / "frontend" / "chart_data.json"
BASELINE = ROOT / "data" / "baseline"


def source_folders(runs):
    """{source: [folders]} across all runs, oldest first."""
    found = {}
    for path in sorted(runs.glob("*/sources/*/manifest.json"), key=lambda p: p.stat().st_mtime):
        found.setdefault(path.parent.name, []).append(path.parent)
    return found


def snapshot(runs=RUNS, out=LATEST):
    """Write one combined folder with the same layout as a run. Returns its manifest.

    Each source's records are merged across every run, newest copy winning, because some sources (publisher
    feeds, Mastodon tags) only return recent items and a later run can hold fewer records than an earlier one.
    """
    folders = source_folders(runs)
    if not folders:
        raise SystemExit("No collected data yet. Run python -m backend.collect first.")
    staging = out.with_name(out.name + ".tmp")
    shutil.rmtree(staging, ignore_errors=True)
    records, coverage = [], {}
    for name, found in sorted(folders.items()):
        merged = {}
        for folder in found:
            merged.update((r["record_id"], r) for r in chart_data.read_rows(folder / "records.jsonl"))
        rows = sorted(merged.values(), key=lambda r: (r["created_at_utc"], r["record_id"]))
        target = staging / "sources" / name
        target.mkdir(parents=True)
        collect.write_jsonl(target / "records.jsonl", rows)
        collect.write_jsonl(target / "responses.jsonl", collect.responses(rows))
        report = json.loads((found[-1] / "manifest.json").read_text(encoding="utf-8"))
        report = {**report, "record_count": len(rows), "response_candidates": len(collect.responses(rows)),
                  "last_post_utc": max((r["created_at_utc"] for r in rows), default=None)}
        collect.write_manifest(target / "manifest.json", report)
        coverage[name] = {**report, "folder": f"sources/{name}", "run": found[-1].parent.parent.name,
                          "runs": [f.parent.parent.name for f in found]}
        records += rows
    records.sort(key=lambda r: (r["created_at_utc"], r["record_id"]))
    quality.tag_duplicates(records)
    replies = collect.responses(records)
    collect.write_jsonl(staging / "records.jsonl", records)
    collect.write_jsonl(staging / "responses.jsonl", replies)
    collect.write_jsonl(staging / "audit.jsonl", quality.audit_sample(records))
    manifest = {"start_inclusive": min(r["start_inclusive"] for r in coverage.values()),
                "end_exclusive": max(r["end_exclusive"] for r in coverage.values()),
                "sources": coverage, "record_count": len(records), "response_candidates": len(replies),
                "created_at_utc": sources.now()}
    collect.write_manifest(staging / "manifest.json", manifest)
    for cache in ("sentiment.jsonl", "relevance.jsonl", "emotion.jsonl"):  # keep model results; only new records are scored
        if (out / cache).exists():
            shutil.copy(out / cache, staging / cache)
    shutil.rmtree(out, ignore_errors=True)
    staging.rename(out)
    return manifest


def refresh(out=LATEST, dashboard=DASHBOARD, sentiment=True):
    """Rebuild the dashboard snapshot, scoring sentiment with the model when it is installed."""
    records = chart_data.read_rows(out / "records.jsonl")
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    labels, method, sorted_counts, feelings = {}, "Reviewed labels", {}, {}
    if sentiment:
        try:
            sorted_counts = analysis.relevance(out, records)
            if sorted_counts:  # keep the shared records in step with what the dashboard counts
                with (out / "records.jsonl").open("w", encoding="utf-8") as handle:
                    handle.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        except ImportError:
            pass
    if sentiment:
        try:
            labels = chart_data.model_labels(out, records, chart_data.MODEL)
            method = f"Model: {chart_data.MODEL}"
        except ImportError:
            print("Sentiment skipped: install backend/requirements-sentiment.txt to score replies.", flush=True)
    data = chart_data.summarize(records, manifest, labels, method)
    if sentiment:
        try:
            feelings = analysis.emotions(out, records)
        except ImportError:
            pass
    data["analysis"] = analysis.summarize(records, labels, feelings, sorted_counts)
    if (BASELINE / "records.jsonl").exists():
        rows = chart_data.read_rows(BASELINE / "records.jsonl")
        try:
            known = chart_data.model_labels(BASELINE, rows, chart_data.MODEL) if sentiment else {}
        except ImportError:
            known = {}
        data["baseline"] = chart_data.baseline(rows, json.loads((BASELINE / "manifest.json").read_text()), known)
        try:
            data["baseline"]["emotion"] = analysis.baseline_emotions(rows, analysis.emotions(BASELINE, rows)
                                                                     if sentiment else {})
        except ImportError:
            pass
        shutil.copytree(BASELINE, out / "baseline", dirs_exist_ok=True)  # one folder holds everything to share
    dashboard.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Dashboard refreshed: {len(records)} records, {data['sentiment_n']} scored → {dashboard.relative_to(ROOT)}",
          flush=True)


def push_dashboard(dashboard=DASHBOARD):
    """Commit only the dashboard snapshot and push it so the hosted Streamlit app redeploys."""
    path = str(dashboard.relative_to(ROOT))
    def git(*args):
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if not git("status", "--porcelain", "--", path).stdout.strip():
        print("Dashboard unchanged; nothing to push.", flush=True)
        return
    commit = git("commit", "-m", "Refresh dashboard data", "--", path)
    push = git("push", "origin", "HEAD:main") if commit.returncode == 0 else commit
    print("Dashboard pushed to GitHub; Streamlit Cloud redeploys in a minute or two."
          if push.returncode == 0 else f"Dashboard push failed: {(push.stderr or push.stdout).strip()}", flush=True)


def finish(publish=False, sentiment=True):
    snapshot()
    refresh(sentiment=sentiment)
    if publish:
        push_dashboard()


def main():
    collect.load_env()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--publish", action="store_true", help="Push the refreshed dashboard data to GitHub")
    parser.add_argument("--no-sentiment", action="store_true", help="Skip model sentiment scoring")
    args = parser.parse_args()
    finish(args.publish, not args.no_sentiment)


if __name__ == "__main__":
    main()
