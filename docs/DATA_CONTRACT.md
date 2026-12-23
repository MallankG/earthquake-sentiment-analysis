# Data files and fields

The collector writes UTF-8 JSON Lines (`.jsonl`), with one record per line and schema version `0.2` (0.2 adds `language` and `language_basis`). Each run has a fixed start and cutoff.

| File | What it contains |
| --- | --- |
| `data/runs/<run>/records.jsonl` | Validated records across enabled sources, with relevance decisions and duplicate references where found |
| `data/runs/<run>/responses.jsonl` | Text replies and comments retained or awaiting relevance review |
| `data/runs/<run>/audit.jsonl` | Deterministic, stratified sample for human relevance review |
| `data/runs/<run>/manifest.json` | Window, unique record and candidate totals, source status, counts and notes |
| `data/runs/<run>/sources/<source>/` | That source's records, responses and manifest |
| `data/runs/<run>/sentiment.jsonl` | Per-record model sentiment label, confidence and model name, written by `chart_data --model` |
| `data/baseline/` | Baseline day records (general LA posts and news from November 27–28), one file per source under `sources/`, combined in `records.jsonl`, with `sentiment.jsonl` once scored. Records carry `"period": "baseline"` and a `baseline` quality decision |
| `data/latest/` | Same layout as a run, built after every run from each source's most recently written folder. `manifest.json` lists the run each source came from. `sentiment.jsonl` keeps model scores so later refreshes only score new replies. Upload this folder to the shared Drive folder by hand |
| `data/checkpoints.sqlite` | Bluesky and GDELT saved records, the time each has covered, and the searches used |
| `data/x-spend.sqlite` | Local X spending reservations, saved pages and resume checkpoint |
| `frontend/chart_data.json` | Dashboard snapshot with counts, source status, sentiment aggregates and official USGS event coordinates, DYFI intensity per ZIP (`felt_zip`), news headline sentiment (`news_sentiment`, `news_sentiment_daily`), baseline day counts and sentiment (`baseline`) and the build time (`generated_at`) |

## Record fields

| Fields | Meaning |
| --- | --- |
| `schema_version`, `event_id`, `source`, `native_id`, `record_id` | Record provenance. The record ID combines the source and its original ID. The event ID identifies the study. |
| `record_type`, `parent_record_id`, `context` | Content type, known parent, and available thread context |
| `created_at_utc`, `timestamp_basis`, `collected_at_utc` | Timestamp used for the window, what it means, and when it was collected. For example, GDELT's timestamp is its indexing time. |
| `text`, `url`, `queries` | Cleaned text, source link where available, and matching queries or seed references |
| `reactions`, `media`, `metadata` | Source-specific reaction counts, attachment references, and other optional details |
| `language`, `language_basis` | ISO 639 language code, and `platform` if the source tagged it or `detected` if estimated from the text. Null when unknown. |
| `quality`, `duplicate_of` | Relevance decision and reason, claim-review flag, and reference to a detected exact-text duplicate if present |

Storm-only matches are discarded. Other ambiguous messages can remain in the response queue. Search overlap is deduplicated by source record ID. The combined file also flags longer exact-text duplicates. Engagement counts are platform-specific snapshots and do not measure sentiment.

## Review and charts

In an audit copy, set `human_relevance` to `relevant`, `irrelevant`, or `storm_only`. Keep evidence links for claims reviewed. For the dashboard's reviewed sentiment input, add `human_sentiment` as `positive`, `neutral`, or `negative` for relevant records. The optional `--model` path instead produces automated multilingual sentiment counts.

Posts sorted by the relevance model have `quality.reason` `model_relevant` or `model_irrelevant`, `quality.rules_decision: "review"` and `quality.relevance_score`. Per-record model output is in `data/latest/relevance.jsonl` and `emotion.jsonl` (`record_id`, `result`, `model`). In `chart_data.json`, `analysis` holds `source_stats`, `relevance_sorted`, `emotion`, `emotion_daily`, `topics`, `topic_sentiment` and `sentiment_hours`, and `baseline.emotion` holds the day before's emotions. All are counts.

USGS felt reports are records with `record_type: "felt_report_zip"`, empty text, and `metadata` holding `zip`, `cdi` (community intensity), `responses`, `distance_km`, `population` and `coordinates`. They are aggregate USGS data, not posts. Their time is the USGS product update time.

Keep labels, credentials and media local. Collected records in `data/latest/` and `data/baseline/` are committed to the private repository only. The dashboard uses aggregate counts and official earthquake locations. It shows USGS felt-report intensity by ZIP code, but it does not have post coordinates or ZIP-level sentiment. See the [dashboard guide](../frontend/README.md) to generate a snapshot.
