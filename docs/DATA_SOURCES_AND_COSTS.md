# Data Sources, Queries, Access, and Costs

## 1. Source priority

The collector starts with free sources. X is optional. See the [collector guide](../backend/README.md#x-pilot) for the $100 starting budget and resume commands.

| Priority | Source | In-scope data | Access and caveat | Expected direct cost |
| --- | --- | --- | --- | --- |
| P0 | USGS | Mainshock, aftershocks, ShakeMap, DYFI, PGA/PGV/MMI products | Public authoritative APIs/products | $0 |
| P0 | X | Matching posts, replies, quotes, metrics and optional media references | Full-archive search in resumable one-hour windows | $100 suggested starting cap |
| P0 | Bluesky | Posts, replies, repost/like counts, embeds | Public API/search or Jetstream as permitted; no claim of global completeness | $0 |
| P1 | Reddit | Submissions, comments, scores, subreddit and timestamps | [Reddit for Researchers](https://support.reddithelp.com/hc/en-us/articles/49381918834964-Reddit-for-Researchers-Program) via BigQuery. The project has no integration yet. | Free for approved noncommercial academic research |
| P1 | YouTube | Video/channel metadata, comments, reply threads, metrics | Official Data API quota and storage/derived-metric policy review | $0 at default quota |
| P1 | GDELT | News article metadata, outlet, language, time, URL, themes/tone where available | News discovery; article text collection must respect publisher terms | $0 |
| P2 | Mastodon | Public statuses, hashtag timelines, replies and visible metrics from selected instances | Federated and instance-dependent; not a complete global archive | $0 |
| P2 | Meta Content Library | Public Facebook/Instagram/Threads research outputs | Controlled cleanroom; programmatic download is restricted | $0 after approval |
| P2 | TikTok Research API | Public videos, comments, captions/transcripts and metrics | Qualified-researcher application and approval | $0 after approval |

Do not use browser automation to bypass platform APIs, authentication, cleanrooms, rate limits, or download restrictions.

## 2. Fixed time and event filters

- Start: `2026-11-28T17:00:00Z` (9:00 AM PST).
- Mainshock: `2026-11-28T17:30:29Z`.
- End: runtime parameter `COLLECTION_END_UTC`, written into every manifest.
- Initial analysis cutoff: the latest fully reconciled collection run, not the time a report happens to be generated.
- Major aftershocks: derive from USGS within the study region and window; record their event IDs and timestamps in a dimension table.

## 3. Query design

Use multiple narrow queries rather than one opaque expression. Merge by stable source ID and preserve the query IDs that matched each record.

### Positive concept groups

Earthquake terms:

`earthquake`, `quake`, `aftershock`, `tremor`, `shaking`, `seismic`, `temblor`, `sismo`, `terremoto`, `ShakeAlert`, `USGS`, `did you feel it`, `DYFI`

Location/event terms:

`Los Angeles`, `LA`, `L.A.`, `Manhattan Beach`, `Hermosa Beach`, `Redondo Beach`, `South Bay`, `LAX`, `Southern California`, `SoCal`

Impact/response terms:

`felt it`, `damage`, `crack`, `broken glass`, `power outage`, `evacuated`, `fire department`, `earthquake mode`, `alert`, `shelter`, `inspection`

Spanish seed terms:

`sismo`, `temblor`, `terremoto`, `replica`, `sacudida`, `Los Angeles`, `Manhattan Beach`

### Storm exclusion group

`storm`, `rain`, `flood`, `flooding`, `atmospheric river`, `weather`, `wind`, `hail`, `mudslide`, `tormenta`, `lluvia`, `inundacion`

Do not discard a record merely because it contains a storm term. Apply this decision order:

1. Retain if it has a stable link to the USGS event, an earthquake-specific hashtag, direct felt-shaking language, or an earthquake term plus an in-scope location.
2. Exclude as `storm_only` if weather evidence is present and earthquake evidence is absent.
3. Send ambiguous or mixed content to the relevance classifier/manual audit.

### Candidate X query families

- `(earthquake OR quake OR aftershock OR tremor OR temblor) ("Los Angeles" OR "Manhattan Beach" OR "South Bay" OR LAX OR SoCal) -is:retweet`
- `(sismo OR terremoto OR temblor OR replica) ("Los Angeles" OR "Manhattan Beach" OR "Bahia Sur") -is:retweet`
- `(ShakeAlert OR USGS OR "did you feel it") (LA OR "Los Angeles" OR "Manhattan Beach") -is:retweet`
- Earthquake hashtags and verified local authority/account posts in a separate query family.

Reposts are collected through referenced-post relationships or a separate measured sample so original discourse and amplification are not conflated.

## 4. X budget and checkpoint

At [X's listed pricing](https://docs.x.com/x-api/getting-started/pricing), $100 covers up to 20,000 post reads before count requests and other costs. Set the same total limit in `.env` and the X Developer Console. Leave auto-recharge off. Run the count first to estimate query matches.

The collector saves its original cutoff, the last fully covered time and the in-progress page. Use `--x-status` to see whether the window is complete. Check billed usage in the X console and raise the total budget only when more reads are needed.

## 5. Reactions and media

- Store reaction counts as snapshots with `observed_at_utc`; counts change over time.
- Keep platform-native reactions separate. Do not collapse likes, reposts, comments, views, and upvotes into one score without a documented transformation.
- Store media identifiers, type, source URL, alt text, dimensions, and perceptual hash when permitted.
- Download media only when platform terms, copyright, and research approval permit it. Default to metadata/URL storage.
- Never perform face recognition, identity inference, or home-location inference.
- If adding OCR or image labels, retain the confidence and model version.

## 6. News collection

Use GDELT for broad discovery, then retain publisher URL, headline, outlet, publication time, language, location mentions, and an access timestamp. Do not copy full copyrighted articles unless licensed. Analyze headlines, snippets supplied by the API, and permitted metadata; maintain a separate list of authoritative local sources such as USGS, Los Angeles Fire Department, city/county agencies, LAX, and established local newsrooms.

## 7. Completeness manifest

Each run manifest must contain:

- source and API endpoint;
- query ID and exact query text;
- requested and actual UTC start/end;
- pagination cursors/pages attempted and completed;
- returned, retained, excluded, duplicate, and error counts;
- HTTP/rate-limit summaries without secrets;
- cost estimate and actual usage where available;
- collector version, schema version, and checksum list;
- known gaps, policy restrictions, and retry status.

## 8. Access decisions needed before implementation

- Name the USC account and data owner for every platform application.
- Confirm whether the study has IRB exemption/not-human-subjects determination.
- Decide whether Meta and TikTok approval work is worth the schedule delay.
- Keep X, YouTube, Google Drive, and optional platform credentials local. Apply for Reddit research access separately.
- Approve the Google Drive restricted/public folder permissions.

## 9. Additional sources

- [LAFD news](https://lafd.org/news) and [Cal OES](https://www.caloes.ca.gov/) for inspection notices and emergency response.
- [Southern California Earthquake Data Center](https://scedc.caltech.edu/recent/) for regional seismic records.
- [EMSC/LastQuake](https://www.emsc-csem.org/) for additional felt-report context, subject to event coverage and reuse terms.
- Agency photos and licensed footage for visual evidence with known capture times and reuse rights.
