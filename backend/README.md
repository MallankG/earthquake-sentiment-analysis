# Data collection

| File | Responsibility |
| --- | --- |
| `collect.py` | UTC window, source selection, unified export and coverage |
| `sources.py` | API and news adapters, plus the X spending ledger |
| `quality.py` | Record validation, storm filtering, deduplication and audit scoring |
| `media.py` | Downloads of individually approved direct media files |
| `tests/` | Offline regression tests |

## Sources and credentials

Run from the repository root. The default starts November 28, 2026 at 9 AM PST and fixes the cutoff at invocation. Repeat `--source`, for example `--source bluesky --source usgs`, to pick free sources. Use `--end` with an ISO UTC date to reproduce a window.

Use `.env.example` as the template for a local `.env`. Reddit needs an approved OAuth app and reviewed thread IDs. YouTube needs an API key and reviewed video IDs. Confirm permitted storage and analysis for each source. Mastodon instances and publisher RSS feeds are comma-separated HTTPS URLs. Bluesky credentials are optional. GDELT indexing and publisher update timestamps are labeled. Firecrawl can supplement approved publisher or agency pages when feeds provide too little context.

## X pilot

Add an X Bearer Token to your local `.env`. In the X Developer Console, manually fund the project, disable auto-recharge and set a $50 spending limit. The local collector reserves up to $50 across runs in `data/x-spend.sqlite`. Preserve the ledger and use the console limit to cover multiple checkouts or shared account use.

```sh
python3 -m backend.collect --x-count
python3 -m backend.collect --x-only --max-pages 100
python3 -m backend.collect --include-x --max-pages 100
```

The count call is metered. At [$0.005 per post read](https://docs.x.com/x-api/getting-started/pricing), $50 is a theoretical 10,000 posts before counts or other costs. Search covers accessible posts that match the query, and the default query omits reposts. Recent search is limited to seven days. The collector selects full archive for older windows when the app has access. If counts exceed the budget, split the window and allocate reads to the mainshock, aftershocks and later periods before collecting. Alternatives include an institutionally licensed archive or X's written permission, subject to coverage and reuse rights.

X records include media attachment IDs. Expand URLs only after confirming the maximum extra billable cost per 100-post page and setting `X_MEDIA_PAGE_RESERVE_MILLIDOLLARS` accordingly. A zero value keeps expansions off.

## Outputs and validation

Every run writes a private local directory under `data/runs/`.

- `records.jsonl` contains one row per source-native ID with UTC timestamps, timestamp basis, source, matching queries, reactions, media and a quality decision.
- `audit.jsonl` contains a deterministic, stratified review sample. Label `human_relevance` as `relevant`, `irrelevant`, or `storm_only`. Run `python3 -m backend.collect --evaluate path/to/labeled.jsonl` for weighted precision, recall and storm contamination. The study targets at least 95% relevance precision on human-labeled data.
- `manifest.json` records retrieval counts, filtering counts, failures and the data cutoff. A partial source can still contribute usable records. A failed request gives no evidence of zero activity.

Use retained records as candidates and inspect the review queue for implicit felt reports. The claim flag is a review aid. Record an evidence URL and the human verdict for claims checked against official bulletins or independent reporting. The analysis plan follows the paper's RoBERTa benchmark and joins reactions to USGS products.

## Media

Adapters preserve photo and video references where the source provides them. YouTube collects seeded video metadata and top-level comments. For authorized copies, create a local JSONL manifest with `record_id`, `url` and `rights_basis`, then run `python3 -m backend.media path/to/approved-media.jsonl`. The downloader accepts supported direct HTTPS image, MP4 and WebM files up to 100 MiB and records SHA-256 checksums. HLS playlists and YouTube watch pages stay as references. Keep media, audit samples and source records in restricted storage.
