"""Conservative triage and a reproducible human-label audit."""

import hashlib
import html
import re
import unicodedata
from collections import Counter, defaultdict
from urllib.parse import urlsplit

QUAKE = re.compile(r"\b(earthquakes?|quakes?|aftershocks?|tremors?|terremotos?|sismos?|temblor(?:es)?|réplicas?|shakealert|felt (?:it|the shaking)|did you feel it)\b", re.I)
PLACE = re.compile(r"\b(los [aá]ngeles|manhattan beach|hermosa beach|redondo beach|south bay|southern california|socal|lax|torrance|el segundo|la county)\b", re.I)
WEATHER = re.compile(r"\b(storms?|rain|flood(?:s|ing|ed)?|atmospheric river|mudslides?|tormentas?|lluvia|inundaci[oó]n|inundaciones)\b", re.I)
FELT = re.compile(r"\b(felt that|ground shook|did anyone else feel)\b", re.I)
CLAIM = re.compile(r"\b(damage(?:d)?|collapse(?:d)?|cracks?|broken glass|injur(?:y|ies|ed)|deaths?|fatalit(?:y|ies)|tsunami|outages?|evacuat\w*|daños?|heridos?|muertos?)\b", re.I)
TEXT_URL = re.compile(r"https?://\S+", re.I)


def normalize(value, is_html=False):
    if is_html:
        value = html.unescape(re.sub(r"<[^>]*>", " ", value))
    return " ".join(unicodedata.normalize("NFC", value).split())


def validate(record):
    for key in ("schema_version", "event_id", "source", "record_id", "native_id",
                "record_type", "created_at_utc", "collected_at_utc", "timestamp_basis"):
        if not isinstance(record[key], str) or not record[key].strip():
            raise ValueError(f"invalid {key}")
    if not isinstance(record["text"], str) or not isinstance(record["context"], str):
        raise ValueError("invalid text or context")
    if record["url"] and urlsplit(record["url"]).scheme not in ("http", "https"):
        raise ValueError("invalid link scheme")
    if any(type(n) is not int or (n < 0 and k != "score") for k, n in record["reactions"].items()):
        raise ValueError("invalid reaction count")
    for asset in record["media"]:
        if not isinstance(asset.get("type"), str):
            raise ValueError("missing media type")
        for key in ("url", "preview_url", "preview_image_url"):
            if asset.get(key) and urlsplit(asset[key]).scheme != "https":
                raise ValueError("invalid media URL")


def classify(record):
    text = record["text"]
    earthquake = bool(QUAKE.search(text))
    location = bool(PLACE.search(text))
    weather = bool(WEATHER.search(text))
    direct_link = bool(re.search(r"https://earthquake\.usgs\.gov/earthquakes/eventpage/ci41581136\b",
                                 text, re.I))
    decision = "review"
    reason = "ambiguous"
    if record["source"] == "usgs":
        decision, reason = "retain", "official_catalog"
    elif weather and not earthquake and not direct_link:
        decision, reason = "exclude", "storm_only"
    elif record["source"] == "news_seed":
        decision, reason = "retain", "curated_event_article"
    elif direct_link or (earthquake and location):
        decision, reason = "retain", "event_link" if direct_link else "quake_and_location"
    elif FELT.search(text):
        reason = "felt_report_requires_review"
    elif not earthquake and not record["context"]:
        decision, reason = "exclude", "no_quake_evidence"
    elif record["context"]:
        reason = "thread_context_requires_review"
    # shortcut: lexical flags miss implicit references and novel claims, validate against human labels.
    return {"decision": decision, "reason": reason, "mixed_weather": weather and earthquake,
            "claim_status": "needs_verification" if CLAIM.search(text) and record["source"] != "usgs"
            else "not_assessed", "version": "rules-1"}


def tag_duplicates(records):
    clusters = {}
    for record in records:
        normalized = TEXT_URL.sub("", record["text"]).casefold().strip()
        # Short reactions like “I felt it” can be independent observations.
        if len(normalized) >= 45:
            bucket = "article" if record["record_type"] == "article" else record["source"]
            key = (bucket, normalized)
            if key in clusters:
                record["duplicate_of"] = clusters[key]
            else:
                clusters[key] = record["record_id"]


def audit_sample(records, per_group=15):
    groups = defaultdict(list)
    for record in records:
        q = record["quality"]
        if record["source"] != "usgs":
            groups[(record["source"], q["decision"], q["reason"], q["mixed_weather"])].append(record)
    sample = []
    for key, rows in sorted(groups.items()):
        group = sorted(rows, key=lambda r: hashlib.sha256(r["record_id"].encode()).digest())[:per_group]
        sample.extend({k: r[k] for k in ("record_id", "source", "text", "context", "url", "quality")}
                      | {"human_relevance": None, "human_claim_status": None, "evidence_url": None,
                         "audit_weight": len(rows) / len(group)} for r in group)
    return sample


def evaluate(rows):
    """Evaluate relevance against adjudicated labels, weighted by sample stratum."""
    rows = list(rows)
    labeled = [r for r in rows if r.get("human_relevance") in ("relevant", "irrelevant", "storm_only")]
    if not labeled or len(rows) != len(labeled):
        raise ValueError("label every audit row relevant, irrelevant, or storm_only before scoring")
    counts = Counter()
    for r in labeled:
        relevant = r["human_relevance"] == "relevant"
        retained = r["quality"]["decision"] == "retain"
        w = r.get("audit_weight", 1)
        counts["tp" if relevant and retained else "fp" if retained else "fn" if relevant else "tn"] += w
        if retained and r["human_relevance"] == "storm_only":
            counts["storm_false_positives"] += w
    def ratio(n, d):
        return n / d if d else None
    retained = counts["tp"] + counts["fp"]
    return {"labeled": len(labeled), "weighted_counts": dict(counts),
            "precision": ratio(counts["tp"], retained),
            "recall": ratio(counts["tp"], counts["tp"] + counts["fn"]),
            "storm_contamination": ratio(counts["storm_false_positives"], retained)}
