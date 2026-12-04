"""Export aggregate data for the Streamlit dashboard. Text and post IDs stay local."""

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")
MAINSHOCK = datetime.fromisoformat("2026-11-28T09:30:29-08:00")
SOCIAL = {"bluesky", "mastodon", "reddit", "x", "youtube"}
LABELS = {"positive", "neutral", "negative"}


def read_rows(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def local_time(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(PACIFIC)


def baseline_label(record, analyzer):
    """Score English earthquake replies from sources enabled for this baseline."""
    if record["source"] not in {"bluesky", "mastodon", "x"} or record["quality"]["decision"] != "retain":
        return None
    meta = record.get("metadata", {})
    languages = meta.get("languages") or [meta.get("language") or ""]
    if not all(lang.lower().split("-")[0] == "en" for lang in languages):
        return None
    score = analyzer.polarity_scores(record["text"])["compound"]
    return "positive" if score >= 0.05 else "negative" if score <= -0.05 else "neutral"


def summarize(records, manifest, labels, analyzer=None):
    daily, hourly, sources, polarity, by_day, scored = (Counter() for _ in range(6))
    events = []
    seen = set()
    for record in records:
        key = record["record_id"]
        if key in seen or record.get("duplicate_of"):
            continue
        seen.add(key)
        source = record["source"]
        stamp = local_time(record["created_at_utc"])
        day = stamp.date().isoformat()
        if source == "usgs":
            metadata = record["metadata"]
            lon, lat, _ = metadata["coordinates"]
            events.append({"time": stamp.isoformat(), "longitude": lon, "latitude": lat,
                           "magnitude": metadata["magnitude"], "event": metadata["relation"]})
        if source not in SOCIAL or not record.get("text", "").strip():
            continue
        if record["quality"].get("reason") == "storm_only":
            continue
        if record["record_type"] in ("reply", "comment"):
            decision = record["quality"]["decision"]
            sources[source, decision] += 1
            if decision != "exclude":
                daily[day, source] += 1
                if abs((stamp - MAINSHOCK).total_seconds()) <= 12 * 3600:
                    hourly[stamp.replace(minute=0, second=0, microsecond=0).isoformat()] += 1
            label = baseline_label(record, analyzer) if analyzer else labels.get(key)
            if decision != "exclude" and label in LABELS:
                polarity[label] += 1
                by_day[day, label] += 1
                scored[source] += 1
    candidates = Counter()
    for (_, source), count in daily.items():
        candidates[source] += count
    return {
        "window": {k: manifest[k] for k in ("start_inclusive", "end_exclusive")},
        "coverage": [{"source": name, "status": item["status"]}
                     for name, item in manifest["sources"].items()],
        "daily": [{"day": day, "source": src, "responses": n} for (day, src), n in sorted(daily.items())],
        "hourly": [{"hour": hour, "responses": n} for hour, n in sorted(hourly.items())],
        "review": [{"source": src, "decision": decision, "responses": n}
                   for (src, decision), n in sorted(sources.items())],
        "sentiment": [{"label": label, "responses": n} for label, n in sorted(polarity.items())],
        "sentiment_daily": [{"day": day, "label": label, "responses": n}
                            for (day, label), n in sorted(by_day.items())],
        "sentiment_method": "VADER English baseline" if analyzer else "Reviewed labels",
        "sentiment_n": sum(polarity.values()),
        "scoring_coverage": [{"source": source, "status": status, "responses": count}
                             for source in sorted(candidates)
                             for status, count in (("Scored", scored[source]),
                                                   ("Unscored", candidates[source] - scored[source]))],
        "events": events,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    method = parser.add_mutually_exclusive_group()
    method.add_argument("--labels", type=Path, help="JSONL with record_id, human_relevance and human_sentiment")
    method.add_argument("--vader", action="store_true", help="Score English replies that passed relevance rules")
    parser.add_argument("--output", type=Path, default=Path("frontend/chart_data.json"))
    args = parser.parse_args()
    labels = {r["record_id"]: r["human_sentiment"] for r in read_rows(args.labels)
              if r.get("human_relevance") == "relevant" and r.get("human_sentiment") in LABELS} if args.labels else {}
    manifest = json.loads((args.run / "manifest.json").read_text(encoding="utf-8"))
    analyzer = None
    if args.vader:
        try:
            from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
        except ImportError:
            parser.error("Install the optional sentiment package: python3 -m pip install -r backend/requirements-sentiment.txt")
        analyzer = SentimentIntensityAnalyzer()
    data = summarize(read_rows(args.run / "records.jsonl"), manifest, labels, analyzer)
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
