# Los Angeles Earthquake Social Response Study

This project collects and audits public reactions to the November 28, 2026 Los Angeles-area earthquake sequence.

## Quick start

Open a terminal in this project folder. With Python 3.10 or newer, run:

```sh
python3 -m backend.collect
```

The default run starts Bluesky, USGS, GDELT, Google News and the curated news index at the same time, plus YouTube, publisher feeds and other sources configured in `.env`. Each source reports when it finishes, how many items it saved and whether coverage was limited. The final line shows where to find the run.

After every run the collector combines each source's newest results into `data/latest/` and rebuilds `frontend/chart_data.json`, so the local dashboard always shows the latest data. Add `--publish` to push that file to GitHub so the hosted Streamlit app redeploys. Upload `data/latest/` to the shared Google Drive folder by hand when collection is done:

```sh
python3 -m backend.collect --include-x --max-pages 300 --publish
```

Run the same command again whenever you want newer data. Bluesky, GDELT and X resume from the last hour they finished, and each new run folder contains everything collected so far. Install `backend/requirements.txt` once so every record gets a language code. See the [overnight collection notes](backend/README.md#overnight-collection) for the X checkpoint and how to check coverage.

## Where to find the data

```text
data/latest/            every source's newest results combined; same layout as a run, plus sentiment.jsonl
data/runs/la-quake-…/
  responses.jsonl       replies and comments to review before sentiment scoring
  records.jsonl         all sources together, one record per line
  audit.jsonl           sample to label by hand
  manifest.json         collection dates, counts and coverage gaps
  sources/
    bluesky/            records, responses and a report for Bluesky
    usgs/               records and a report for the earthquake catalog
    gdelt/              records and a report for news search
    google_news/        records and a report for Google News headlines
    news_seed/          records and a report for selected news articles
    youtube/, rss/, mastodon/, x/ …  one folder per other source that ran
```

Each configured source gets its own folder, even when it returns zero records. Use the combined `responses.jsonl` for the review queue. The news and USGS records help verify claims and explain the event timeline.

## Sources and data collected

Counts are from the run finished December 4, 2026, covering November 28, 2026 9:00 AM PST (17:00 UTC) to December 4, 2026 07:32 UTC. "Replies" are the comments and replies that go to sentiment review. They are already included in "Records". Each later run adds to these numbers.

| Source | What it provides | Records | Replies | Status |
| --- | --- | ---: | ---: | --- |
| Bluesky | Public posts from 23 English and Spanish quake searches, plus the replies under matching posts | 19,209 | 4,032 | Limited: some hours hit the page cap |
| X | Posts matching quake terms with LA place names or an LA location, plus replies, from the full archive | 14,399 | 2,035 | Complete |
| YouTube | Quake videos that mention LA places, with their comments and replies | 24,383 | 24,165 | Limited: search page cap reached |
| Mastodon | Public posts under nine quake and LA hashtags on five servers | 2,441 | 281 | Complete |
| Google News | Headlines and links from 15 English and 4 Spanish searches, one day at a time | 2,031 | — | Limited: 100 results per search per day on the busiest days |
| GDELT | Worldwide news articles matching quake terms and LA place names | 325 | — | Partial: covered to November 28, 23:00 UTC before rate limits; resumes next run |
| Publisher feeds | Latest items from LA Times, KTLA, ABC7, LAist and CBS LA | 135 | — | Complete (feeds hold only recent items) |
| USGS | Official earthquake catalog (times, magnitudes, locations) and "Did You Feel It?" intensity by ZIP code | 482 | — | Complete |
| Selected stories | Hand-picked news articles about the event | 3 | — | Complete |
| Nextdoor | Public neighborhood posts and comments near the epicenter | 0 | 0 | Waiting for API approval |
| **Total** | Cross-source duplicates are tagged in `records.jsonl`, not removed | **63,408** | **30,513** | |

The dashboard counts 25,468 posts and 30,017 replies: social posts, quote posts, YouTube videos, replies and comments, without duplicates or items judged off-topic. Its sentiment charts score 14,799 of them: the Bluesky, Mastodon and X posts and replies in supported languages that passed the relevance checks. YouTube posts and comments are counted but not scored.

## Access and cost

| Source | What you need |
| --- | --- |
| Bluesky | Free and rate-limited. Add `BLUESKY_IDENTIFIER` and an app password (Bluesky Settings → Privacy and security → App passwords) to get complete search results. [Bluesky limits](https://bsky.network/docs/rate-limits/) |
| USGS and news | USGS, GDELT, Google News RSS search and the included news index need no key or paid plan. `.env.example` lists LA Times, KTLA, ABC7, LAist and CBS LA feeds, which only hold each outlet's newest items. Publisher feeds can be added if available. [USGS data](https://earthquake.usgs.gov/data/software/) · [GDELT API](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) |
| YouTube | A Google Cloud API key. The collector searches for quake videos that mention LA places and reads their comments, within `YOUTUBE_QUOTA_UNITS` (default 8,000 of the free 10,000 daily units). Extra video IDs are optional. [YouTube quotas](https://developers.google.com/youtube/data/determine_quota_cost) |
| Mastodon | Free. `.env.example` lists five servers that allow public hashtag reads without a login. [Mastodon public timelines](https://docs.joinmastodon.org/methods/timelines/) |
| Nextdoor | Free, but the Search API is a beta that needs approval. Set `NEXTDOOR_ACCESS_TOKEN` once approved. It only returns posts from the last 7 days, so collect before December 5, 2026. [Nextdoor Search API](https://developer.nextdoor.com/docs/overview-copy-1) |
| X | Optional and paid per use. The suggested cap is $99.95. The collector can resume after a top-up. [X pricing](https://docs.x.com/x-api/getting-started/pricing) |
| Firecrawl | Optional fallback news search with a free limited plan. It runs only when GDELT fails or returns nothing, and spends at most `FIRECRAWL_MAX_CREDITS` (default 20) per run. [Firecrawl pricing](https://www.firecrawl.dev/pricing) |

Copy `.env.example` to `.env` if you need optional credentials, or edit the existing local `.env`. Keep keys out of Git. The [collector guide](backend/README.md) shows which part of the code handles each source.

## Fixed scope

- Event: USGS `ci41581136`, M5.0, 5 km southwest of Manhattan Beach, California.
- Event origin: 2026-11-28 09:30:29 PST / 2026-11-28 17:30:29 UTC.
- Collection start: 2026-11-28 09:00:00 PST / 2026-11-28 17:00:00 UTC.
- Collection end: 7 days after the mainshock, 2026-12-05 09:30 PST / 17:30 UTC. Earlier runs stop at the time they start.
- Baseline: the 24 hours before the collection start (2026-11-27 17:00 UTC to 2026-11-28 17:00 UTC), with general Los Angeles searches and no quake terms. See [Baseline day](#baseline-day).
- Topic: the mainshock, felt shaking, aftershocks, damage, alerts, response, recovery, and public reactions.
- Explicit exclusion: storms, flooding, rain, and weather-only discussion. Mixed posts are retained only when they also contain direct earthquake evidence.
- Data: public, policy-compliant content and engagement snapshots only. No private messages, bypassed access controls, or unofficial scraping that violates platform terms.

"All posts" means all records returned by the approved source APIs that match the documented query, time window, pagination rules, and budget. It cannot mean every post on the internet.

## Baseline day

To compare the earthquake week with a normal day, `python3 -m backend.baseline` collects general Los Angeles posts and news from the day before:

- Bluesky: posts naming Los Angeles, Manhattan Beach, Hermosa Beach, Redondo Beach, El Segundo, the South Bay, Torrance or LAX, plus their reply threads.
- X: posts geotagged inside Los Angeles (place or map box), with no keyword filter. A place-name search would have cost about $46 for the day.
- Mastodon: the #losangeles, #socal, #lacounty, #southbay and #longbeach hashtags.
- GDELT and Google News: articles naming the same places.

Every baseline record is kept (no quake-relevance filter) and marked `"period": "baseline"`. Results go to `data/baseline/`. Each source is saved once, so a rerun only collects sources not yet saved (name one with `--source` to collect it again). The dashboard scores the baseline with the same model and shows each quake day's sentiment next to the day before, separately for social posts and for news headlines.

## View the charts

The [Streamlit guide](frontend/README.md) shows how to open the dashboard locally, publish it and refresh the charts after a collection. The dashboard uses the attached Casey et al. paper as a reference for collection and chart ideas and displays this project's Los Angeles event data.

The dashboard has eight views with data in each. Filter by platform or magnitude, switch sentiment between counts and percentages, and check the cutoff and scored sample size before presenting.

- [Collector commands and troubleshooting](backend/README.md)
- [Sources, access, and costs](docs/DATA_SOURCES_AND_COSTS.md)
- [Output files and fields](docs/DATA_CONTRACT.md)
- [Comparison with Casey et al.](docs/DATA_SOURCES_AND_COSTS.md#comparison-with-casey-et-al)
