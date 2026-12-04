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


def summarize(records, manifest, labels):
    daily, hourly, sources, polarity, by_day = (Counter() for _ in range(5))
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
        if record["record_type"] in ("reply", "comment"):
            decision = record["quality"]["decision"]
            sources[source, decision] += 1
            if decision != "exclude":
                daily[day, source] += 1
                if abs((stamp - MAINSHOCK).total_seconds()) <= 12 * 3600:
                    hourly[stamp.replace(minute=0, second=0, microsecond=0).isoformat()] += 1
            label = labels.get(key)
            if decision != "exclude" and label in LABELS:
                polarity[label] += 1
                by_day[day, label] += 1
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
        "events": events,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--labels", type=Path, help="JSONL with record_id, human_relevance and human_sentiment")
    parser.add_argument("--output", type=Path, default=Path("frontend/chart_data.json"))
    args = parser.parse_args()
    labels = {r["record_id"]: r["human_sentiment"] for r in read_rows(args.labels)
              if r.get("human_relevance") == "relevant" and r.get("human_sentiment") in LABELS} if args.labels else {}
    manifest = json.loads((args.run / "manifest.json").read_text(encoding="utf-8"))
    data = summarize(read_rows(args.run / "records.jsonl"), manifest, labels)
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
