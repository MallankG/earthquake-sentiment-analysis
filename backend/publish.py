"""After a run: combine every source's newest results, refresh the dashboard, optionally push it and upload to Drive.

python -m backend.publish [--publish] [--upload] [--no-sentiment]
"""

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import chart_data, collect, quality, sources

ROOT = collect.ROOT
RUNS = ROOT / "data" / "runs"
LATEST = ROOT / "data" / "latest"
DASHBOARD = ROOT / "frontend" / "chart_data.json"


def newest_folders(runs):
    """{source: folder} using each source's most recently written results across all runs."""
    found = sorted(runs.glob("*/sources/*/manifest.json"), key=lambda p: p.stat().st_mtime)
    return {path.parent.name: path.parent for path in found}


def snapshot(runs=RUNS, out=LATEST):
    """Write one combined folder with the same layout as a run. Returns its manifest."""
    folders = newest_folders(runs)
    if not folders:
        raise SystemExit("No collected data yet. Run python -m backend.collect first.")
    staging = out.with_name(out.name + ".tmp")
    shutil.rmtree(staging, ignore_errors=True)
    records, coverage = [], {}
    for name, folder in sorted(folders.items()):
        shutil.copytree(folder, staging / "sources" / name)
        report = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        coverage[name] = {**report, "folder": f"sources/{name}", "run": folder.parent.parent.name}
        records += chart_data.read_rows(folder / "records.jsonl")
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
    if (out / "sentiment.jsonl").exists():  # keep earlier scores so only new replies are scored
        shutil.copy(out / "sentiment.jsonl", staging / "sentiment.jsonl")
    shutil.rmtree(out, ignore_errors=True)
    staging.rename(out)
    return manifest


def refresh(out=LATEST, dashboard=DASHBOARD, sentiment=True):
    """Rebuild the dashboard snapshot, scoring sentiment with the model when it is installed."""
    records = chart_data.read_rows(out / "records.jsonl")
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    labels, method = {}, "Reviewed labels"
    if sentiment:
        try:
            labels = chart_data.model_labels(out, records, chart_data.MODEL)
            method = f"Model: {chart_data.MODEL}"
        except ImportError:
            print("Sentiment skipped: install backend/requirements-sentiment.txt to score replies.", flush=True)
    data = chart_data.summarize(records, manifest, labels, method)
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


def upload(out=LATEST):
    """Copy the combined data to the shared Google Drive folder with rclone."""
    folder = os.getenv("GOOGLE_DRIVE_FOLDER_ID")
    remote = os.getenv("RCLONE_REMOTE", "gdrive")
    if not folder or not shutil.which("rclone"):
        print("Drive upload skipped: install rclone, run `rclone config` to add a Google Drive remote named "
              f"'{remote}', and set GOOGLE_DRIVE_FOLDER_ID in .env. See backend/README.md#google-drive.", flush=True)
        return False
    target = f"{remote}:la-quake-data"
    result = subprocess.run(["rclone", "copy", str(out), target, "--drive-root-folder-id", folder,
                             "--exclude", "*.tmp/**"], capture_output=True, text=True)
    print("Uploaded data/latest to Google Drive folder la-quake-data." if result.returncode == 0
          else f"Drive upload failed: {result.stderr.strip()[-500:]}", flush=True)
    return result.returncode == 0


def finish(publish=False, drive=False, sentiment=True):
    snapshot()
    refresh(sentiment=sentiment)
    if publish:
        push_dashboard()
    if drive:
        upload()


def main():
    collect.load_env()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--publish", action="store_true", help="Push the refreshed dashboard data to GitHub")
    parser.add_argument("--upload", action="store_true", help="Copy data/latest to the Google Drive folder")
    parser.add_argument("--no-sentiment", action="store_true", help="Skip model sentiment scoring")
    args = parser.parse_args()
    finish(args.publish, args.upload, not args.no_sentiment)


if __name__ == "__main__":
    main()
