# Project Plan

## 1. Goal

Build a reproducible, policy-compliant dataset and analysis of public response to the November 28, 2026 Los Angeles-area earthquake sequence, then publish cleaned data, charts, methods, and audit artifacts to a controlled Google Drive folder.

The project adapts Casey et al. (2026), *Social Computing for Post-Earthquake Vulnerability and Resilience Assessment*. The paper's core pattern is retained: sentiment classification, temporal analysis, spatial aggregation, hazard and perceived-intensity comparison, and integration with social vulnerability. This project expands it with multiple platforms, news, reaction metrics, multilingual handling, content relevance validation, data provenance, uncertainty, and optional image analysis.

## 2. Event definition

| Item | Value |
| --- | --- |
| USGS event | `ci41581136` |
| Preferred description | M5.0 - 5 km SW of Manhattan Beach, CA |
| Mainshock time | 2026-11-28 09:30:29 PST / 17:30:29 UTC |
| Primary collection start | 2026-11-28 09:00:00 PST / 17:00:00 UTC |
| Rolling end | `collected_at_utc` from the latest successful run |
| Geographic focus | Los Angeles County, South Bay, greater Los Angeles felt area |
| Sequence scope | Mainshock plus aftershocks linked by USGS event data or direct public discussion |

The 30-minute pre-event slice is the only in-scope baseline requested. It is too short for strong causal claims, so analysis must describe changes as observed associations rather than effects caused by the earthquake.

## 3. Research questions

1. How did public sentiment and discrete emotions change after the mainshock and major aftershocks?
2. Which needs, damage reports, alerts, rumors, and recovery topics appeared, and how quickly?
3. How did reactions differ by platform, language, time, and location-confidence tier?
4. Do online reactions align with USGS ShakeMap PGA/PGV, DYFI intensity and response counts, and verified damage or service-disruption reports?
5. Where do high distress signals overlap with CDC/ATSDR Social Vulnerability Index values?
6. How much do conclusions change under different relevance filters, model choices, geographic assumptions, and IVI weights?

## 4. Success criteria

- Every retained record has source, stable source ID, UTC timestamp, collection timestamp, query version, and provenance.
- Raw responses remain immutable; normalized and analysis layers are rebuildable from manifests.
- At least 95% of a labeled relevance sample is earthquake-related after filtering, with storm-only false positives reported separately.
- Sentiment and emotion models are evaluated on a manually labeled, platform-stratified sample before full inference.
- Duplicate and cross-post handling is measured, deterministic, and reversible.
- Aggregate outputs suppress small cells and do not expose precise personal locations.
- The X pilot defaults to a $50 cumulative local cap, backed by the account spending limit. A larger budget requires a separate decision.
- The Google Drive upload is idempotent, produces checksums and a manifest, and is verified after upload.
- A second agent can reproduce the analysis from documentation without relying on chat history.

## 5. Repository architecture

```text
Muin/
  backend/       collectors, normalization, analysis, export, tests
  frontend/      local review dashboard and chart viewer, tests
  docs/          method, contracts, source decisions, handoff
  data/          ignored local data layers and manifests
  outputs/       ignored generated figures, tables, reports
```

The backend is the source of truth. The frontend reads only documented aggregate files or a read-only local API. There is no reason to build the frontend until the normalized schema and first aggregate dataset are stable.

## 6. Work phases

### Phase 0 - Governance and access

Deliverables:

- Confirm USC research/IRB determination, platform terms, retention policy, and publication rules with Professor Muin.
- Create platform applications and credentials only for approved sources.
- Create a private Google Drive project folder with least-privilege access.
- Freeze event window, geographic boundary, query version `v1`, spending limits, and data owners.

Exit gate: written approval for source list, retention, and public-output rules.

### Phase 1 - Urgent source capture

Priority is X because the recent-search endpoint covers only the last seven days. Capture it before the requested start time falls outside that window; otherwise use full-archive search.

Deliverables:

- Run count-only queries first and estimate volume and spend.
- Start with approved free sources. If X is enabled, count matches and collect under the $50 pilot cap.
- Collect Bluesky, Reddit if access is approved, YouTube metadata/comments, selected Mastodon instances, and GDELT news.
- Collect USGS event, aftershock, ShakeMap, DYFI, and product metadata.
- Save one manifest per source and run, including query, cursor coverage, API errors, counts, and cutoff.

Exit gate: pagination coverage reconciles with source counts or all gaps are documented.

### Phase 2 - Normalize, clean, and deduplicate

Deliverables:

- Convert source payloads into the canonical schema in `DATA_CONTRACT.md`.
- Normalize timestamps to UTC while preserving original offsets.
- Normalize text without destroying raw text, emojis, hashtags, URLs, or language evidence.
- Hash author identifiers with a project salt; restrict the mapping and raw layer.
- Detect exact duplicates, reposts, quotes, syndicated news, and near-duplicate text/media.
- Apply relevance and storm-exclusion labels with reason codes and confidence.
- Produce data-quality and attrition reports for every filter stage.

Exit gate: schema, referential integrity, time bounds, and duplicate tests pass.

### Phase 3 - Human annotation and model validation

Deliverables:

- Draw a platform-, language-, time-, and relevance-stratified sample.
- Double-label relevance, sentiment, emotion, information type, damage/need signal, and storm-only status.
- Resolve disagreements and report inter-annotator agreement.
- Benchmark a disaster-domain transformer, the paper's TweetEval/RoBERTa baseline, and a simple lexicon baseline.
- Choose models using macro F1 and class-level recall, not accuracy alone.

Exit gate: documented model card and error analysis approved before full-corpus inference.

### Phase 4 - Analysis

Deliverables:

- Platform and combined volume curves around the mainshock and major aftershocks.
- Sentiment probability and emotion prevalence in 10-minute, hourly, and daily bins where sample size permits.
- Topic/need categories, rumor corrections, media presence, and reaction-rate trends.
- Location-confidence-aware maps and comparisons with ShakeMap/DYFI/SVI.
- Pearson and Spearman correlations with confidence intervals, multiple-testing correction, and sensitivity checks.
- Integrated Vulnerability Index baseline plus weight sensitivity; never present the 50/50 weighting as uniquely correct.
- Cross-platform comparison with sampling and demographic-bias caveats.

Exit gate: every chart is traceable to a versioned aggregate and passes suppression/privacy rules.

### Phase 5 - Review interface

Build only the smallest read-only local interface needed to inspect filters, examples, maps, and charts. It must not expose raw author identifiers or precise personal coordinates.

Exit gate: reviewer can trace an aggregate to de-identified examples and provenance without editing source data.

### Phase 6 - Report and reproducibility package

Deliverables:

- Methods report, executive summary, data dictionary, source manifest, limitations, and chart catalog.
- Machine-readable Parquet aggregates plus CSV copies for professor review.
- Reproduction instructions, environment lock, tests, and checksums.
- A public-safe package separated from restricted raw data.

Exit gate: clean-room reproduction succeeds from approved inputs.

### Phase 7 - Google Drive publication

Use OAuth or a service account scoped only to the target folder. Use resumable uploads for large files. Upload to a staging folder, verify checksums and file counts, then promote the manifest as complete.

Proposed Drive layout:

```text
LA_Earthquake_2026/
  00_admin/
  01_methods/
  02_restricted_data/
  03_cleaned_data/
  04_analysis/
  05_figures/
  06_reports/
  07_reproducibility/
```

Raw platform content stays restricted. Public sharing should use aggregates, permitted identifiers, and short de-identified examples only.

## 7. Core improvements over the paper

- Cross-platform evidence instead of X-only data.
- Reactions and engagement captured as time-stamped snapshots, not treated as static truth.
- Explicit storm-only exclusion with a labeled audit set.
- Multilingual classification and language-level error reporting.
- Geolocation confidence tiers instead of treating a place bounding-box centroid as exact.
- Content relevance and sentiment validation on this specific disaster.
- Uncertainty intervals, multiple-testing correction, missingness analysis, and IVI sensitivity.
- Optional OCR/object-level image features without face recognition or identity inference.
- Immutable raw data, query manifests, checksums, and deletion/compliance workflows.

## 8. Risks and decisions

| Risk | Treatment |
| --- | --- |
| X volume exceeds budget | Count first, then allocate the $50 pilot across event phases |
| Seven-day X window expires | Collect immediately or use full-archive search |
| "All posts" is unattainable | Define completeness against approved APIs, queries, cursors, time, and budget |
| Storm and flood contamination | Rule filter plus supervised relevance label plus manual audit |
| Weak 30-minute pre-event baseline | Avoid causal language; optionally request a separate background baseline later |
| Sparse geotags | Use confidence tiers; do not infer home location from profile text |
| Platform demographic bias | Report platform-specific results and avoid population prevalence claims |
| Deleted content or policy changes | Run compliance/deletion checks and preserve only permitted derivatives |
| Model bias or sarcasm | Human validation, error analysis, probability outputs, and sensitivity checks |
| Media copyright/privacy | Store URLs/metadata by default; download only when terms and research approval allow |

## 9. Authoritative references

- USGS event: https://earthquake.usgs.gov/earthquakes/eventpage/ci41581136/executive
- X pricing: https://docs.x.com/x-api/getting-started/pricing
- X recent search: https://docs.x.com/x-api/posts/search/quickstart/recent-search
- X full archive: https://docs.x.com/x-api/posts/search/quickstart/full-archive-search
- Bluesky rate limits: https://bsky.network/docs/rate-limits/
- Reddit Data API terms: https://redditinc.com/policies/data-api-terms
- YouTube quota: https://developers.google.com/youtube/data/determine_quota_cost
- Mastodon public data: https://docs.joinmastodon.org/client/public/
- Meta Content Library: https://developers.facebook.com/documentation/meta-content-library
- TikTok Research API: https://developers.tiktok.com/products/research-api/
- USGS developer resources: https://earthquake.usgs.gov/data/software/
- CDC/ATSDR SVI: https://www.atsdr.cdc.gov/place-health/php/svi/svi-data-documentation-download.html
- Google Drive uploads: https://developers.google.com/workspace/drive/api/guides/manage-uploads
