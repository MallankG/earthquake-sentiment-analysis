"""Export aggregate data for the Streamlit dashboard. Text and post IDs stay local."""

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")
MAINSHOCK = datetime.fromisoformat("2026-11-28T09:30:29-08:00")
SOCIAL = {"bluesky", "mastodon", "nextdoor", "x", "youtube"}
LABELS = {"positive", "neutral", "negative"}
POSTS = {"post", "quote", "video"}  # original posts, quote posts and YouTube uploads
RESPONSES = {"reply", "comment"}


def read_rows(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def local_time(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(PACIFIC)


MODEL = "cardiffnlp/twitter-xlm-roberta-base-sentiment"
MODEL_LANGUAGES = {"ar", "de", "en", "es", "fr", "hi", "it", "pt"}  # languages the model was trained on
SCORED_SOURCES = {"bluesky", "mastodon", "nextdoor", "x"}  # YouTube stays out under its API policies
NEWS = {"gdelt", "google_news", "rss", "news_seed", "firecrawl"}  # headlines are scored separately from posts


def eligible(record):
    """Retained posts, replies, comments and news headlines in a language the model supports."""
    social = record["source"] in SCORED_SOURCES and record["record_type"] in POSTS | RESPONSES
    news = record["source"] in NEWS and record["record_type"] == "article"
    return ((social or news) and record["quality"]["decision"] == "retain" and record.get("text", "").strip()
            and record.get("language") in MODEL_LANGUAGES and not record.get("duplicate_of"))


def label_name(raw):
    raw = raw.lower()
    return {"label_0": "negative", "label_1": "neutral", "label_2": "positive"}.get(raw, raw)


def score(records, classify, batch=32, known=None):
    """Return {record_id: {label, confidence}} for eligible records; records already in known are not rescored."""
    scores = {k: v for k, v in (known or {}).items()}
    rows = [r for r in records if eligible(r) and r["record_id"] not in scores]
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        for record, result in zip(chunk, classify([r["text"] for r in chunk])):
            scores[record["record_id"]] = {"label": label_name(result["label"]),
                                           "confidence": round(result["score"], 4)}
    return scores


def model_labels(folder, records, model=MODEL):
    """Score eligible replies, reusing folder/sentiment.jsonl rows from the same model. Raises ImportError
    when transformers is not installed."""
    from transformers import pipeline
    path = folder / "sentiment.jsonl"
    known = {r["record_id"]: {"label": r["label"], "confidence": r["confidence"]}
             for r in (read_rows(path) if path.exists() else []) if r.get("model") == model}
    pending = sum(1 for r in records if eligible(r) and r["record_id"] not in known)
    classify = pipeline("text-classification", model=model, truncation=True, max_length=512) if pending else None
    scores = score(records, classify, known=known)
    with path.open("w", encoding="utf-8") as handle:
        for key, result in scores.items():
            handle.write(json.dumps({"record_id": key, **result, "model": model}) + "\n")
    return {key: result["label"] for key, result in scores.items()}


def summarize(records, manifest, labels, method="Reviewed labels"):
    daily, hourly, sources, polarity, by_day, scored, news, news_day = (Counter() for _ in range(8))
    events, felt = [], []
    seen = set()
    for record in records:
        key = record["record_id"]
        if key in seen or record.get("duplicate_of"):
            continue
        seen.add(key)
        source = record["source"]
        stamp = local_time(record["created_at_utc"])
        day = stamp.date().isoformat()
        if record["record_type"] == "felt_report_zip":
            metadata = record["metadata"]
            lon, lat = metadata["coordinates"] or (None, None)
            felt.append({"zip": metadata["zip"], "cdi": metadata["cdi"], "responses": metadata["responses"],
                         "distance_km": metadata["distance_km"], "longitude": lon, "latitude": lat})
            continue
        if source == "usgs":
            metadata = record["metadata"]
            lon, lat, _ = metadata["coordinates"]
            events.append({"time": stamp.isoformat(), "longitude": lon, "latitude": lat,
                           "magnitude": metadata["magnitude"], "event": metadata["relation"]})
        if source in NEWS and labels.get(key) in LABELS:
            news[labels[key]] += 1
            news_day[day, labels[key]] += 1
        if source not in SOCIAL or not record.get("text", "").strip():
            continue
        if record["quality"].get("reason") == "storm_only":
            continue
        kind = "reply" if record["record_type"] in RESPONSES else "post" if record["record_type"] in POSTS else None
        if kind:
            decision = record["quality"]["decision"]
            sources[source, decision] += 1
            if decision != "exclude":
                daily[day, source, kind] += 1
                if abs((stamp - MAINSHOCK).total_seconds()) <= 12 * 3600:
                    hourly[stamp.replace(minute=0, second=0, microsecond=0).isoformat()] += 1
            label = labels.get(key)
            if decision != "exclude" and label in LABELS:
                polarity[label] += 1
                by_day[day, label] += 1
                scored[source] += 1
    candidates = Counter()
    for (_, source, _), count in daily.items():
        candidates[source] += count
    return {
        "window": {k: manifest[k] for k in ("start_inclusive", "end_exclusive")},
        "generated_at": manifest.get("created_at_utc"),
        "coverage": [{"source": name, "status": item["status"]}
                     for name, item in manifest["sources"].items()],
        "daily": [{"day": day, "source": src, "kind": kind, "responses": n}
                  for (day, src, kind), n in sorted(daily.items())],
        "hourly": [{"hour": hour, "responses": n} for hour, n in sorted(hourly.items())],
        "review": [{"source": src, "decision": decision, "responses": n}
                   for (src, decision), n in sorted(sources.items())],
        "sentiment": [{"label": label, "responses": n} for label, n in sorted(polarity.items())],
        "sentiment_daily": [{"day": day, "label": label, "responses": n}
                            for (day, label), n in sorted(by_day.items())],
        "news_sentiment": [{"label": label, "responses": n} for label, n in sorted(news.items())],
        "news_sentiment_daily": [{"day": day, "label": label, "responses": n}
                                 for (day, label), n in sorted(news_day.items())],
        "sentiment_method": method,
        "sentiment_n": sum(polarity.values()),
        "scoring_coverage": [{"source": source, "status": status, "responses": count}
                             for source in sorted(candidates)
                             for status, count in (("Scored", scored[source]),
                                                   ("Unscored", candidates[source] - scored[source]))],
        "events": events,
        "felt_zip": sorted(felt, key=lambda r: r["zip"]),
    }


def baseline(records, manifest, labels):
    """Sentiment and volume for the day before the earthquake, split into social posts and news."""
    counts, tally = Counter(), Counter()
    for record in records:
        if record.get("duplicate_of"):
            continue
        group = "news" if record["source"] in NEWS else "social"
        counts[group] += 1
        if labels.get(record["record_id"]) in LABELS:
            tally[group, labels[record["record_id"]]] += 1
    return {"window": {k: manifest[k] for k in ("start_inclusive", "end_exclusive")},
            "counts": [{"group": g, "records": n} for g, n in sorted(counts.items())],
            "sentiment": [{"group": g, "label": label, "responses": n} for (g, label), n in sorted(tally.items())]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    method = parser.add_mutually_exclusive_group()
    method.add_argument("--labels", type=Path, help="JSONL with record_id, human_relevance and human_sentiment")
    method.add_argument("--model", nargs="?", const=MODEL,
                        help=f"Score retained replies with a Hugging Face sentiment model (default {MODEL})")
    parser.add_argument("--output", type=Path, default=Path("frontend/chart_data.json"))
    args = parser.parse_args()
    labels = {r["record_id"]: r["human_sentiment"] for r in read_rows(args.labels)
              if r.get("human_relevance") == "relevant" and r.get("human_sentiment") in LABELS} if args.labels else {}
    manifest = json.loads((args.run / "manifest.json").read_text(encoding="utf-8"))
    records = read_rows(args.run / "records.jsonl")
    method = "Reviewed labels"
    if args.model:
        try:
            import transformers  # noqa: F401
        except ImportError:
            parser.error("Install the sentiment packages: python3 -m pip install -r backend/requirements-sentiment.txt")
        labels = model_labels(args.run, records, args.model)
        method = f"Model: {args.model}"
    data = summarize(records, manifest, labels, method)
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
