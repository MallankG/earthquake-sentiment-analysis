# Data collection

| File | Responsibility |
| --- | --- |
| `collect.py` | UTC window, source selection, unified export and coverage |
| `sources.py` | One named function per source. See the map below. |
| `quality.py` | Record validation, storm filtering, deduplication and audit scoring |
| `media.py` | Downloads of individually approved direct media files |
| `tests/` | Offline regression tests |

## Sources and credentials

Run from the repository root. The default starts November 28, 2026 at 9 AM PST and fixes the cutoff at invocation. Repeat `--source`, for example `--source bluesky --source usgs`, to pick free sources. Use `--end` with an ISO UTC date to reproduce a window.

Use `.env.example` as the template for a local `.env`. YouTube needs an API key and reviewed video IDs. Mastodon instances and publisher RSS feeds are comma-separated HTTPS URLs. Bluesky credentials are optional. The root README explains access and costs.

| Source | Function in [sources.py](sources.py) | What it collects |
| --- | --- | --- |
| Bluesky | `bluesky` | Posts and replies from matching discussions |
| YouTube | `youtube` | Video details, comments and replies |
| Mastodon | `mastodon` | Public hashtag posts |
| X | `x_posts` | Matching posts or result counts within the spending cap |
| USGS | `usgs` | Official earthquake times, magnitudes and hazard references |
| GDELT / feeds / selected stories | `gdelt`, `rss`, `news_seeds` | News headlines and links |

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

The enabled sources run in parallel with the same cutoff. Each source writes `records.jsonl`, `responses.jsonl` and `manifest.json` under `sources/<source>/` as it finishes. The top-level files combine those results, and cross-source duplicate tags are added in the combined record file.

- `records.jsonl` contains one row per source-native ID with UTC timestamps, timestamp basis, source, matching queries, reactions, media and a quality decision.
- `responses.jsonl` is the review queue for public replies and comments with text. It includes retained and ambiguous responses. The parent ID and available thread title or root text are kept as context. The sentiment input is the reply or comment text.
- `audit.jsonl` contains a deterministic, stratified review sample. Label `human_relevance` as `relevant`, `irrelevant`, or `storm_only`. Run `python3 -m backend.collect --evaluate path/to/labeled.jsonl` for weighted precision, recall and storm contamination. The study targets at least 95% relevance precision on human-labeled data.
- `manifest.json` records retrieval counts, filtering counts, failures and the data cutoff. A partial source can still contribute usable records. A failed request gives no evidence of zero activity.

Use retained records as candidates and inspect the review queue for implicit felt reports. The claim flag is a review aid. Record an evidence URL and the human verdict for claims checked against official bulletins or independent reporting. The analysis plan follows the paper's RoBERTa benchmark and joins reactions to USGS products.

## Public-response sources and analysis order

- Bluesky expands relevant search results with replies through the public thread API, up to three levels and 20 threads per run. Actual coverage and request limits are recorded in the manifest.
- Potential Reddit communities include r/LosAngeles, r/SouthBayLA and r/burbank. Access for this study requires the Reddit for Researchers program. The legacy developer API adapter is outside the collection runner.
- YouTube collects comments and nested replies under selected local newsroom videos using the Data API. Replies are capped per video and per thread. The environment template includes NBC Los Angeles and CBS Los Angeles video IDs.
- Mastodon is an optional sample of public hashtag discussions from configured instances. X is an optional additional comparison when enabled.

Collect and validate first. Deduplicate and screen for earthquake relevance, then resolve ambiguous context and label a sample by source and language. Benchmark sentiment on the labeled sample before scoring accepted comments. Add reviewed first-person original posts as a separate group. Use news and USGS for event context and claim corroboration, and keep likes and repost counts as engagement measures. Aggregate accepted results by source and time with sample sizes and coverage limits.

## Media

Adapters preserve photo and video references where the source provides them. For authorized copies, create a local JSONL manifest with `record_id`, `url` and `rights_basis`, then run `python3 -m backend.media path/to/approved-media.jsonl`. The downloader accepts supported direct HTTPS image, MP4 and WebM files up to 100 MiB and records SHA-256 checksums. HLS playlists and YouTube watch pages stay as references. Keep media, audit samples and source records in restricted storage.
