# Data sources and costs

Start with the free sources. The event window starts at **9:00 AM PST on November 28, 2026**, with the M5.0 Manhattan Beach mainshock at 9:30:29 AM PST. The run report records the cutoff. The collection is earthquake-focused and discards storm-only material.

| Source | Collected | Access and collection limits |
| --- | --- | --- |
| Bluesky | Results of 23 keyword searches per hour, public thread replies up to six levels, reactions and available attachments | Free. An app password is recommended; without it the public API refuses later result pages. Search results are limited. [Bluesky API limits](https://bsky.network/docs/rate-limits/) |
| X | Matching posts and replies, public engagement counts, attachment IDs and optional expanded media links | Paid full-archive search. One-hour windows proceed oldest-first and can resume. [X pricing](https://docs.x.com/x-api/getting-started/pricing) |
| YouTube | Quake videos found by search plus any selected IDs, with metadata, comments and replies | API key and quota apply. The automated sentiment baseline excludes this source. [YouTube quotas](https://developers.google.com/youtube/data/determine_quota_cost) · [YouTube policies](https://developers.google.com/youtube/terms/developer-policies) |
| Mastodon | Public posts under nine quake and LA hashtags on five servers | Free and keyless on the servers in `.env.example`. Some servers require a login. Each server shows what has federated to it. [Mastodon timelines](https://docs.joinmastodon.org/methods/timelines/) |
| Nextdoor | Public "anyone" posts near the epicenter, nested comments, reactions, neighborhood name, Nextdoor category and agency type | Free beta Search API, approval case by case. Posts older than 7 days are not returned. Author names are not stored. [Nextdoor Search API](https://developer.nextdoor.com/docs/overview-copy-1) |
| GDELT, Google News, news feeds and curated news | Headlines, URLs, outlet and available publication or indexing time | No key for GDELT or the curated index. Publisher feeds vary, and GDELT can throttle requests. [GDELT article search](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) |
| USGS | Earthquake catalog entries, available product references, and “Did You Feel It?” intensity and report counts per ZIP code | Public data. The dashboard maps cataloged earthquake locations. [USGS tools](https://earthquake.usgs.gov/data/software/) |

Reddit is supported but off until Reddit approves API access. Since late 2025 every new Reddit API user must request approval under the [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy), and approval can be slow. With approved credentials, the collector searches 15 LA-area subreddits for quake threads and reads their comments. Facebook, Instagram, Threads and TikTok are outside the collection because their research APIs need institutional approval. Bing News RSS was tested and left out: it returns about 10 recent items with no date search. Firecrawl is an optional news fallback. It searches only when GDELT fails or returns nothing, with a per-run credit cap (`FIRECRAWL_MAX_CREDITS`, default 20, about 3 searches of 10 results). Results with relative dates such as "3 hours ago" are marked `relative_search_date`, and undated results are skipped. [Reddit for Researchers](https://support.reddithelp.com/hc/en-us/articles/49381918834964-Reddit-for-Researchers-Program)

## X budget and resume

The suggested starting cap is **$99.95**, or up to 19,990 post reads at the published rate before other charges. Set the total limit in `.env` and the X console. Count requests and the demo are metered. The collector reserves per attempt, including retries. Check billed usage in the X console before increasing the cap. [X pricing](https://docs.x.com/x-api/getting-started/pricing)

The default X query combines earthquake language with local place names or X location tags and accepts links to the exact USGS event. A geography-only option samples tagged local posts without topic keywords. Both exclude reposts, and both can miss public reactions. See the [X commands](../backend/README.md#x-pilot) to run a demo, inspect the checkpoint, or extend a completed window.

## Coverage and media

Use `manifest.json` to see what each source returned, why it stopped, and which records were discarded. A run may end with partial results because of a page limit, provider restriction, or spending cap. A provider's searchable results cover a sample of public activity.

The collector keeps media references when available. Downloading an authorized direct file is a separate step in the [media guide](../backend/README.md#media).

## Comparison with Casey et al.

[Casey et al. (2026)](https://doi.org/10.1061/NHREFO.NHENG-2467) report 969,878 posts in a ten-day, geographically filtered Twitter stream around the 2019 Ridgecrest sequence. Our November 2026 Manhattan Beach study uses retrospective archive searches and selected discussion threads across platforms. Geography-only X search is closer to the paper's sampling approach. The default hybrid search also retrieves event posts without usable location tags when they mention local places or link to the USGS event.

The dashboard adapts response volume, event timing, sentiment categories, and earthquake mapping. It adds relevance and scoring coverage. USGS “Did You Feel It?” ZIP summaries give an official ZIP-level shaking layer. The paper's ZIP-level sentiment comparisons and before/after estimates still need post locations and baseline data that this collection does not have. A percentage match would misrepresent coverage because the events, windows, and selection rules differ.
