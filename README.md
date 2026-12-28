# Los Angeles Earthquake Social Response Study

This project collects and audits public reactions to the November 28, 2026 Los Angeles-area earthquake sequence.

It pulls posts, replies and news from Bluesky, X, YouTube, Mastodon, news searches and the USGS earthquake catalog, filters them for the quake, scores sentiment (whether a post sounds negative, neutral or positive) and emotions with multilingual models, and shows the results in a Streamlit dashboard.

![Two charts: responses per hour on November 28, peaking at 3,773 in the 11 AM hour, and sentiment of 49,404 posts and replies: 56% negative, 30% neutral, 14% positive](docs/images/reaction-overview.png)

**Stack:** Python 3.10+ (standard library collectors), Hugging Face Transformers and PyTorch for the models, Streamlit for the dashboard, `unittest` with GitHub Actions for tests.

## Quick start

Open a terminal in this project folder. With Python 3.10 or newer, run:

```sh
python3 -m backend.collect
```

The default run starts Bluesky, USGS, GDELT, Google News and the curated news index at the same time, plus YouTube, publisher feeds and other sources configured in `.env`. Each source reports when it finishes, how many items it saved and whether coverage was limited. The final line shows where to find the run.

After every run the collector combines each source's newest results into `data/latest/` and rebuilds `frontend/chart_data.json`, so the local dashboard always shows the latest data. Add `--publish` to push that file to GitHub so the hosted Streamlit app redeploys. `data/` is git-ignored, so collected records stay on your machine; upload `data/latest/` to the shared Google Drive folder by hand when collection is done:

```sh
python3 -m backend.collect --include-x --max-pages 300 --publish
```

Run the same command again whenever you want newer data. Bluesky, GDELT and X resume from the last hour they finished, and each new run folder contains everything collected so far. Install `backend/requirements.txt` once so every record gets a language code. See the [overnight collection notes](backend/README.md#overnight-collection) for the X checkpoint and how to check coverage.

## Where to find the data

```text
data/latest/            every source's newest results combined; same layout as a run, plus model results
                        (sentiment.jsonl, relevance.jsonl, emotion.jsonl). Local only (git-ignored).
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

Final counts for the full 7 days, November 28, 2026 9:00 AM PST (17:00 UTC) to December 5, 2026 9:30 AM PST (17:30 UTC), collected on December 10–11, 2026. Each source merges every run, so nothing collected earlier is lost. "Replies" are the comments and replies that go to sentiment review. They are already included in "Records".

| Source | What it provides | Records | Replies | Status |
| --- | --- | ---: | ---: | --- |
| YouTube | Quake videos that mention LA places, with their comments and replies | 31,379 | 31,103 | Limited: search page cap reached, and some videos refuse comment requests |
| Bluesky | Public posts from 23 English and Spanish quake searches, plus the replies under matching posts | 20,722 | 4,151 | Complete |
| X | Posts matching quake terms with LA place names or an LA location, plus replies, from the full archive | 14,614 | 2,071 | Complete |
| Mastodon | Public posts under nine quake and LA hashtags on five servers | 2,873 | 315 | Complete |
| Google News | Headlines and links from 15 English and 4 Spanish searches, one day at a time | 2,646 | — | Limited: 100 results per search per day on the busiest days |
| USGS | Official earthquake catalog (32 events) and "Did You Feel It?" intensity for 653 ZIP codes (28,402 reports) | 685 | — | Complete |
| GDELT | Worldwide news articles matching quake terms and LA place names | 507 | — | Complete (collected December 11 with repeated retries) |
| Publisher feeds | Items from LA Times, KTLA, ABC7, LAist and CBS LA | 153 | — | Complete (feeds hold only recent items) |
| Selected stories | Hand-picked news articles about the event | 3 | — | Complete |
| Nextdoor | Public neighborhood posts and comments near the epicenter | 0 | 0 | Not collected: API access needs approval, and its search only reaches back 7 days |
| **Total** | Cross-source duplicates are tagged in `records.jsonl`, not removed | **73,582** | **37,640** | |

The dashboard counts 16,359 posts and 34,599 replies: social posts, quote posts, YouTube videos, replies and comments, without duplicates or items judged off-topic. Of the 48,362 items the keyword rules could not decide, the relevance model kept 35,022 (YouTube 29,567, Bluesky 5,122, X 194, Mastodon 139) and excluded 13,340, mostly earthquake reports from elsewhere and unrelated posts. YouTube comments are judged with their video's title, so almost all comments on LA quake videos are kept. X spending was $78.52 of the $99.95 cap.

**Baseline day** (November 27, 9:00 AM to November 28, 9:00 AM PST, general Los Angeles searches): 3,657 records. Bluesky 2,622, X 452 (geotagged in LA), Google News 274, GDELT 249, Mastodon 60.

**Sentiment** (model `cardiffnlp/twitter-xlm-roberta-base-sentiment`, retained items in supported languages):

| | Scored | Negative | Neutral | Positive |
| --- | ---: | ---: | ---: | ---: |
| Social posts and replies, quake week | 49,404 | 56% | 30% | 14% |
| of which YouTube comments | 28,920 | 50% | 30% | 20% |
| Social posts, baseline day | 2,844 | 18% | 69% | 12% |
| News headlines, quake week | 1,565 | 74% | 26% | 0.5% |
| News headlines, baseline day | 451 | 30% | 59% | 11% |

**Emotions** (model `MilaNLProc/xlm-emo-t`): the quake week was 50% fear, 30% joy, 14% anger and 7% sadness (49,404 posts and comments; without YouTube, 81% fear and 12% joy). The baseline day was 73% joy, 13% anger, 8% fear and 7% sadness (2,844 posts). Negative sentiment fell from 58% in the first 24 hours to 53% on days 2–3 and 52% after that.

The baseline uses general LA posts and the quake week uses quake posts, so part of the difference comes from the topic, not only from mood.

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

## Second-stage analysis

`python3 -m backend.publish` (and every collection run) also runs [analysis.py](backend/analysis.py):

- **Model relevance.** Bluesky, Mastodon, X and YouTube posts and comments that the keyword rules left at `review` are sorted (YouTube comments with their video title as context) by a multilingual zero-shot model ([mDeBERTa XNLI](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7)) into "an earthquake in California", "an earthquake in another country" or unrelated. The first becomes `retain` (reason `model_relevant`) and is counted and scored; the rest become `exclude`. The rules' verdict stays in `quality.rules_decision`. Check a sample against hand labels before relying on it: the model can't tell a small Central California quake from this one.
- **Emotions.** Retained social posts and replies (and the baseline day) get anger, fear, joy or sadness from [xlm-emo-t](https://huggingface.co/MilaNLProc/xlm-emo-t).
- **Topics.** Keyword topics in English and Spanish (felt shaking, aftershocks, damage, alerts, airport, injuries, utilities, preparedness, magnitude and science, humor), with sentiment per topic.
- **Change over time.** Sentiment in six-hour blocks after the mainshock.
- **All stats.** One table per source: collected, duplicates, posts, replies, relevance decisions and sentiment counts.

Model results are cached in `data/latest/relevance.jsonl` and `emotion.jsonl`, so later refreshes only score new records.

## View the charts

The [Streamlit guide](frontend/README.md) shows how to open the dashboard locally, publish it and refresh the charts after a collection. The dashboard uses the Casey et al. (2026) paper on the 2019 Ridgecrest earthquakes as a reference for collection and chart ideas and displays this project's Los Angeles event data.

The dashboard has five tabs (Responses, Sentiment, Emotions and topics, USGS events, All stats) holding the fourteen charts listed in the Streamlit guide. Filter by platform or magnitude, switch sentiment between counts and percentages, and check the cutoff and scored sample size before presenting.

- [Collector commands and troubleshooting](backend/README.md)
- [Sources, access, and costs](docs/DATA_SOURCES_AND_COSTS.md)
- [Output files and fields](docs/DATA_CONTRACT.md)
- [Comparison with Casey et al.](docs/DATA_SOURCES_AND_COSTS.md#comparison-with-casey-et-al)

## Tests

```sh
python3 -m unittest discover -s backend/tests -v
```

The same command runs on every push through GitHub Actions (`.github/workflows/tests.yml`). The tests are offline and need no API keys.

## Why

When an earthquake hits, people react online within minutes, but those reactions are spread across many platforms and mixed with unrelated posts. I wanted one careful, repeatable dataset of how people responded to this quake, with clear limits on what was and was not collected, so the sentiment numbers can be trusted and compared with a normal day.

## What I learned

- Making long API collections resumable with hour-by-hour checkpoints in SQLite, so a crash or a rate limit never loses data.
- Respecting rate limits and budgets: per-host pacing, retries with growing delays, honoring Retry-After headers, and a hard spending cap for the paid X API.
- Cleaning social data before scoring it: removing duplicates across platforms, filtering out storm-only posts, and using a zero-shot model (a model that sorts text into labels it was never trained on) for posts the keyword rules could not decide.
- Running multilingual sentiment and emotion models from Hugging Face and caching their results so later runs only score new records.
- Comparing against a baseline day, and stating where the comparison is weak (general LA posts versus quake posts).

## License

MIT License with Claude Restriction. See [LICENSE](LICENSE).
