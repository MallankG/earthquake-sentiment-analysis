# Data collection

| File | Responsibility |
| --- | --- |
| `collect.py` | UTC window, source selection, unified export and coverage |
| `sources.py` | One named function per source. See the map below. |
| `quality.py` | Record validation, storm filtering, deduplication and audit scoring |
| `x_checkpoint.py` | Resumable full-archive X collection and progress reporting |
| `checkpoint.py` | Resumable hour-by-hour collection for Bluesky and GDELT |
| `chart_data.py` | Aggregate snapshot for Streamlit, with optional multilingual model sentiment |
| `media.py` | Downloads of individually approved direct media files |
| `tests/` | Offline regression tests |

## Sources and credentials

Run from the repository root. The default starts November 28, 2026 at 9 AM PST and fixes the cutoff at invocation. Repeat `--source`, for example `--source bluesky --source usgs`, to pick free sources. Use `--end` with an ISO UTC date to reproduce a window.

Use `.env.example` as the template for a local `.env`. YouTube needs an API key; video IDs are optional extras. Mastodon instances and publisher RSS feeds are comma-separated HTTPS URLs, and `.env.example` lists working ones. Bluesky credentials are optional. The root README explains access and costs.

| Source | Function in [sources.py](sources.py) | What it collects |
| --- | --- | --- |
| Bluesky | `bluesky` | Posts from 23 English and Spanish searches, including a bare "earthquake" search, and replies from matching discussions |
| YouTube | `youtube` | Searches for quake videos naming LA places, then video details, comments and replies, within a quota cap |
| Mastodon | `mastodon` | Public posts under nine quake and LA hashtags on each configured server |
| Nextdoor | `nextdoor` | Public "anyone" posts and comments within 15 miles of the epicenter |
| X | `x_posts` | Matching posts or result counts within the spending cap |
| USGS | `usgs`, `dyfi_zips` | Official earthquake times, magnitudes, hazard references and “Did You Feel It?” intensity and report counts per ZIP code |
| GDELT / Google News / feeds / selected stories | `gdelt`, `google_news`, `rss`, `news_seeds` | News headlines and links. GDELT uses one broad query over quake terms and eight LA place names. Google News runs 15 English and 4 Spanish searches one day at a time, because each search returns at most 100 headlines. |
| Firecrawl (fallback) | `firecrawl_news` | News search used only when GDELT fails or is empty, within a per-run credit cap. Force it with `--source firecrawl`. |

## Overnight collection and resuming

Run `python3 -m backend.collect --max-pages 30` for the free and configured sources. Leave `COLLECTION_END_UTC` blank to collect up to the time the command starts. Run the same command again at any time to resume.

Bluesky, GDELT and X walk forward from the oldest hour after the earthquake window start. After each finished slice (one hour for Bluesky and X, six hours for GDELT) they save the slice's posts and the time covered, together. A later run starts from that saved time and extends to the new cutoff. Every run directory still contains everything collected so far, so the newest run is a complete snapshot. Each source manifest reports `last_post_utc`, the newest post saved. The checkpoint note also reports `covered_until_utc`. The newest ten minutes are fetched again next time, because platforms can index posts a few minutes late. Slices that hit a page cap are listed as gaps in the manifest. Raise `--max-pages` if that happens.

Each checkpoint also stores the searches it used. If the search list changes (for example new Bluesky queries), the next run walks the whole window again with the new searches. Records already saved are kept and deduplicated, and the manifest notes the restart.

The other sources (USGS, news, YouTube, Mastodon, Nextdoor) are small or have no time search, so they are read again in full on every run. Bluesky and GDELT progress lives in `data/checkpoints.sqlite`, and X progress lives in `data/x-spend.sqlite`. Delete a checkpoint only to start that source over.

If X is configured and funded, run `python3 -m backend.collect --include-x --max-pages 300` for a combined snapshot or use `--x-only` for X alone. Only one X collection should run at a time. Check `manifest.json` and `python3 -m backend.collect --x-status` before scoring. Each rerun continues from the saved hour and extends the cutoff to now. The one exception is a run stopped partway through the final, shortened hour. The collector then asks you to finish that hour with the printed `--end` first.

Requests are paced per host, including four seconds between X requests and six between GDELT requests within a run. Transient failures, including HTTP 429, can get up to three retries with increasing delays. The collector honors rate-reset and Retry-After headers and stops if the requested wait exceeds 15 minutes. Authentication failures and quota denials stop the affected requests. The X budget reserves money separately for each retry. YouTube has a 500-request safety cap per run. These safeguards help respect limits. Providers can still deny or throttle access.

## X pilot

Add an X Bearer Token to your local `.env` and set `X_SPEND_CAP_USD=99.95` for a $99.95 budget. In the X Developer Console, manually fund the project, disable auto-recharge and set a matching spending limit if available. Preserve the local ledger in `data/x-spend.sqlite` and use the console limit to cover multiple checkouts or shared account use.

The default `hybrid` search looks for earthquake phrases paired with local place names or X location tags and also searches for the exact USGS event link. Set `X_SEARCH_SCOPE=geographic` for a comparison closer to the paper that pulls locally tagged posts without requiring earthquake keywords. That mode can spend money on unrelated posts, so count matches before collecting. The checkpoint holds the query fixed. An existing run keeps its saved query if no scope is explicitly set. [X search operators](https://docs.x.com/x-api/posts/search/integrate/operators#location-operators)

```sh
python3 -m backend.collect --x-count
python3 -m backend.collect --x-demo --end 2026-11-28T20:00:00Z
python3 -m backend.collect --x-only --max-pages 300
python3 -m backend.collect --x-status
```

The demo requests one page of up to 10 posts. It reserves $0.05 in the local spending ledger with media expansions off and leaves the main checkpoint untouched. A retry may reserve another request.

The post collector uses full-archive search with one-hour windows, starting from the oldest hour. X returns newest-first within each hour. The collector saves each page and its continuation token together. `--x-status` shows how far the query has been fully covered, the latest saved post time, and whether the current hour has more pages. The same information appears in the X run report.

After a top-up, update `X_SPEND_CAP_USD` in `.env` to your new **total** limit and raise the limit in the X console. Run the same `--x-only` command again, leaving off `--start` and `--end`. The original cutoff stays fixed, and the output includes all saved X posts for that window. Keep `data/x-spend.sqlite` and the same query and media settings. If X rejects a saved token, the collector keeps its checkpoint and reports the failure for review.

The count call is metered. At [$0.005 per post read](https://docs.x.com/x-api/getting-started/pricing), $99.95 buys up to 19,990 post reads before counts, retries, or other costs. Search covers accessible posts that match the query and excludes reposts. The count command uses recent counts for windows within seven days and archive counts for older windows.

X records include media attachment IDs. Expand URLs only after confirming the maximum extra billable cost per 100-post page and setting `X_MEDIA_PAGE_RESERVE_MILLIDOLLARS` accordingly. A zero value keeps expansions off.

## After each run: dashboard and Google Drive

When a run finishes, [publish.py](publish.py) takes each source's most recently written folder across `data/runs/` and combines them into `data/latest/`. It then scores new replies with the sentiment model (if installed; earlier scores are reused from `data/latest/sentiment.jsonl`) and rewrites `frontend/chart_data.json`. Run `python3 -m backend.publish` to do the same without collecting.

- `--publish` commits only `frontend/chart_data.json` and pushes it to `main`. Streamlit Cloud redeploys within a minute or two.
- `--upload` copies `data/latest/` to the folder `la-quake-data` inside the shared Google Drive folder.
- `--no-sentiment` skips model scoring.

### Google Drive

Uploads use [rclone](https://rclone.org/drive/), which signs in to your own Google account in the browser, so no service account or key file is needed. One-time setup:

```sh
brew install rclone
rclone config
```

In `rclone config`, choose `n` (new remote), name it `gdrive`, pick `drive` (Google Drive), leave client ID and secret blank, choose scope `1` (full access), accept the defaults and say `y` to opening the browser. Then add the shared folder's ID (the part of the folder link after `/folders/`) to `.env`:

```text
GOOGLE_DRIVE_FOLDER_ID=<folder id>
```

Set `RCLONE_REMOTE` if you named the remote something else. Uploads only add or update files; nothing in Drive is deleted. Without rclone or the folder ID, the upload step prints these instructions and the rest of the run is unaffected.

## Outputs and validation

Every run writes a private local directory under `data/runs/`.

The enabled sources run in parallel with the same cutoff. Each source writes `records.jsonl`, `responses.jsonl` and `manifest.json` under `sources/<source>/` as it finishes. The top-level files combine those results, and cross-source duplicate tags are added in the combined record file.

- `records.jsonl` contains one row per source-native ID with UTC timestamps, timestamp basis, source, matching queries, reactions, media and a quality decision.
- `responses.jsonl` is the review queue for public replies and comments with text. It includes retained and ambiguous responses. The parent ID and available thread title or root text are kept as context. The sentiment input is the reply or comment text.
- `audit.jsonl` contains a deterministic, stratified review sample. Label `human_relevance` as `relevant`, `irrelevant`, or `storm_only`. Run `python3 -m backend.collect --evaluate path/to/labeled.jsonl` for weighted precision, recall and storm contamination. The study targets at least 95% relevance precision on human-labeled data.
- `manifest.json` records retrieval counts, filtering counts, failures and the data cutoff. A partial source can still contribute usable records. A failed request gives no evidence of zero activity.

Storm-only matches are discarded before export. The collection report keeps a count of discarded matches, and the review sample can still flag any storm-only false positives the filter missed. See the [data files and fields](../docs/DATA_CONTRACT.md) for the actual export format.

Use retained records as candidates and inspect the review queue for implicit felt reports. For impact claims, record the source and review verdict after checking official bulletins or independent reporting. The dashboard supports human-reviewed labels and a multilingual model baseline. USGS events and ZIP-level felt reports provide a separate context view.

## Language

Every record has `language`, an ISO 639 code, and `language_basis`. The basis is `platform` when the source tags the language (Bluesky, X, Mastodon, GDELT, YouTube videos) and `detected` when `py3langid` estimates it from the text (Nextdoor, YouTube comments, news). Install the detector once with `python3 -m pip install -r backend/requirements.txt`. Without it, untagged records keep `language: null` and the collector prints a reminder. Very short replies are often detected unreliably.

## Public-response sources and analysis order

- Bluesky runs 23 searches per hour of the window (`QUERIES` in `sources.py`). They cover place names, aftershocks, ShakeAlert, "felt that", Spanish terms and a bare "earthquake" search that catches posts with no place name. The relevance rules then sort those posts into retain, review or exclude. Replies from relevant results are expanded through the thread API, up to six levels and 100 threads per hour (`BLUESKY_THREADS`). Actual coverage and request limits are recorded in the manifest. An app password avoids the public API's refusals on later result pages.
- Reddit, Facebook, Instagram, Threads and TikTok are out of scope.
- YouTube searches 13 English and Spanish queries, three pages of 50 each, for videos published in the window. It keeps videos whose title or description names the quake and an LA place, plus any IDs in `YOUTUBE_VIDEO_IDS`, up to `YOUTUBE_MAX_VIDEOS` (200). It then reads their comments and replies. Search costs 100 quota units per page, and other reads cost 1. It stops cleanly at `YOUTUBE_QUOTA_UNITS`. Videos with comments turned off are skipped.
- Mastodon reads the public #earthquake, #quake, #aftershock, #sismo, #temblor, #terremoto, #shakealert, #laquake and #losangeles timelines on mastodon.social, mas.to, sfba.social, mastodon.online and journa.host. These servers allow hashtag reads without a login. The same post seen on several servers is stored once. X is an optional additional comparison when enabled.

Collect and validate first. Deduplicate and screen for earthquake relevance, then resolve ambiguous context and label a sample by source and language. Benchmark sentiment on the labeled sample before scoring accepted comments. Add reviewed first-person original posts as a separate group. Use news and USGS for event context and claim corroboration, and keep likes and repost counts as engagement measures. Aggregate accepted results by source and time with sample sizes and coverage limits.

## Media

Adapters preserve photo and video references where the source provides them. For authorized copies, create a local JSONL manifest with `record_id`, `url` and `rights_basis`, then run `python3 -m backend.media path/to/approved-media.jsonl`. The downloader accepts supported direct HTTPS image, MP4 and WebM files up to 100 MiB and records SHA-256 checksums. HLS playlists and YouTube watch pages stay as references. Keep media, audit samples and source records in restricted storage.
