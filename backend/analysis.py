"""Second-stage analysis: model relevance for the review queue, emotions, topics and sentiment over time.

Model results are cached per record in the data folder (relevance.jsonl, emotion.jsonl) so later refreshes only
score new records. Models need backend/requirements-sentiment.txt; without it, scoring new records raises
ImportError.
"""

import json
import re
from collections import Counter

from . import chart_data

RELEVANCE_MODEL = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"
RELEVANCE_LABELS = ("an earthquake in California", "an earthquake in another country",
                    "something unrelated to earthquakes")
EMOTION_MODEL = "MilaNLProc/xlm-emo-t"
EMOTIONS = ("anger", "fear", "joy", "sadness")
# Transparent keyword topics, English and Spanish. A post can have several. ponytail: keyword lists miss
# paraphrases; swap in a topic model (e.g. BERTopic) if the categories need to be discovered, not chosen.
TOPICS = {
    "Felt shaking": r"\bfelt\b|\bfeel(ing)? it\b|shak|rattl|woke (me )?up|jolt|sway|sacud|lo sent",
    "Aftershocks": r"aftershock|r[ée]plica",
    "Damage": r"damage|crack|collaps|debris|broke|broken|shatter|da[ñn]o",
    "Alerts and ShakeAlert": r"shakealert|myshake|\balert|early warning|\balerta",
    "Airport and travel": r"\blax\b|airport|flight|runway|terminal|aeropuerto",
    "Injuries and safety": r"injur|hurt|\bsafe\b|safety|evacuat|hospital|herid",
    "Utilities": r"power (is )?out|outage|gas leak|water main|electricity|apag",
    "Preparedness": r"prepar|emergency kit|go bag|drop,? cover|earthquake kit",
    "Magnitude and science": r"magnitude|\bm ?[3-6]\.\d|epicent|usgs|fault|seismo|richter|magnitud",
    "Humor": r"\blol\b|lmao|😂|🤣|\bmeme",
}
TOPIC_PATTERNS = {name: re.compile(pattern, re.I) for name, pattern in TOPICS.items()}


def social(record):
    return (record["source"] in chart_data.SCORED_SOURCES and record["record_type"] in
            chart_data.POSTS | chart_data.RESPONSES and record.get("text", "").strip()
            and not record.get("duplicate_of"))


def cached(folder, name, model, records, run, batch=16):
    """{record_id: result} for records, running `run(texts)` only on those not cached in folder/name.jsonl."""
    path = folder / f"{name}.jsonl"
    known = {r["record_id"]: r["result"] for r in (chart_data.read_rows(path) if path.exists() else [])
             if r.get("model") == model}
    pending = [r for r in records if r["record_id"] not in known]
    for i in range(0, len(pending), batch):
        chunk = pending[i:i + batch]
        known.update(zip((r["record_id"] for r in chunk), run(chunk)))
        if i % (batch * 50) == 0:
            print(f"{name}: {i + len(chunk)}/{len(pending)}", flush=True)
    with path.open("w", encoding="utf-8") as handle:
        for key, result in known.items():
            handle.write(json.dumps({"record_id": key, "result": result, "model": model}) + "\n")
    return known


def relevance(folder, records):
    """Sort Bluesky, Mastodon, X and YouTube items the keyword rules left at 'review'. Updates record quality in place
    (the rules' verdict stays in quality.rules_decision) and returns the counts."""
    queue = [r for r in records if social(r) and r["quality"]["decision"] == "review"]
    if queue:
        sort(folder, queue)
    return Counter((r["source"], "relevant" if r["quality"]["decision"] == "retain" else "not relevant")
                   for r in records if social(r) and r["quality"].get("rules_decision") == "review")


def sort(folder, queue):
    classify = None

    def run(chunk):  # imported here, so results that are all cached don't need the model packages
        nonlocal classify
        from transformers import pipeline
        classify = classify or pipeline("zero-shot-classification", model=RELEVANCE_MODEL)
        texts = [(f"{r['context'][:300]}\n\n" if r.get("context") else "") + r["text"][:600] for r in chunk]
        out = classify(texts, list(RELEVANCE_LABELS), hypothesis_template="This text is about {}.", batch_size=16)
        return [{"label": o["labels"][0], "score": round(o["scores"][0], 4)} for o in out]

    results = cached(folder, "relevance", RELEVANCE_MODEL, queue, run)
    for record in queue:
        result = results[record["record_id"]]
        keep = result["label"] == RELEVANCE_LABELS[0]
        record["quality"] = {**record["quality"], "decision": "retain" if keep else "exclude",
                             "reason": "model_relevant" if keep else "model_irrelevant",
                             "rules_decision": "review", "relevance_score": result["score"]}


def emotions(folder, records):
    """Emotion (anger, fear, joy, sadness) for retained social posts and replies in the model's languages."""
    rows = [r for r in records if social(r) and r["quality"]["decision"] == "retain"
            and r.get("language") in chart_data.MODEL_LANGUAGES]
    if not rows:
        return {}
    classify = None

    def run(chunk):
        nonlocal classify
        from transformers import pipeline
        classify = classify or pipeline("text-classification", model=EMOTION_MODEL, truncation=True, max_length=512)
        return [o["label"].lower() for o in classify([r["text"] for r in chunk])]

    return cached(folder, "emotion", EMOTION_MODEL, rows, run)


def topics(text):
    return [name for name, pattern in TOPIC_PATTERNS.items() if pattern.search(text or "")]


def summarize(records, labels, feelings, sorted_counts):
    """Dashboard aggregates for the second-stage analysis. Only counts leave this function."""
    mainshock = chart_data.MAINSHOCK
    emotion, emotion_day, topic, topic_label, hours = (Counter() for _ in range(5))
    for record in records:
        if not social(record) or record["quality"]["decision"] != "retain":
            continue
        key = record["record_id"]
        stamp = chart_data.local_time(record["created_at_utc"])
        day = stamp.date().isoformat()
        if feelings.get(key) in EMOTIONS:
            emotion[feelings[key]] += 1
            emotion_day[day, feelings[key]] += 1
        label = labels.get(key)
        for name in topics(record["text"]):
            topic[name] += 1
            if label in chart_data.LABELS:
                topic_label[name, label] += 1
        if label in chart_data.LABELS:
            since = (stamp - mainshock).total_seconds() / 3600
            if 0 <= since < 7 * 24:
                hours[int(since // 6) * 6, label] += 1
    return {
        "source_stats": source_stats(records, labels),
        "relevance_sorted": [{"source": s, "verdict": v, "responses": n} for (s, v), n in sorted(sorted_counts.items())],
        "emotion": [{"label": k, "responses": n} for k, n in sorted(emotion.items())],
        "emotion_daily": [{"day": d, "label": k, "responses": n} for (d, k), n in sorted(emotion_day.items())],
        "topics": [{"topic": k, "responses": n} for k, n in topic.most_common()],
        "topic_sentiment": [{"topic": t, "label": k, "responses": n} for (t, k), n in sorted(topic_label.items())],
        "sentiment_hours": [{"hours": h, "label": k, "responses": n} for (h, k), n in sorted(hours.items())],
    }


def source_stats(records, labels):
    """One row per source: everything collected, what was kept, and its sentiment mix."""
    stats = {}
    for record in records:
        row = stats.setdefault(record["source"], Counter())
        row["collected"] += 1
        if record.get("duplicate_of"):
            row["duplicates"] += 1
            continue
        kind = record["record_type"]
        row["posts" if kind in chart_data.POSTS else "replies" if kind in chart_data.RESPONSES else "other"] += 1
        row[record["quality"]["decision"]] += 1
        if labels.get(record["record_id"]) in chart_data.LABELS:
            row["scored"] += 1
            row[labels[record["record_id"]]] += 1
    columns = ("collected", "duplicates", "posts", "replies", "other", "retain", "review", "exclude", "scored",
               "negative", "neutral", "positive")
    return [{"source": name, **{c: row[c] for c in columns}} for name, row in sorted(stats.items())]


def baseline_emotions(records, feelings):
    counts = Counter(feelings[r["record_id"]] for r in records
                     if not r.get("duplicate_of") and feelings.get(r["record_id"]) in EMOTIONS)
    return [{"label": k, "responses": n} for k, n in sorted(counts.items())]


