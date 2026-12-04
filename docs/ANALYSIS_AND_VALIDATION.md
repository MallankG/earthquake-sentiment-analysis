# Analysis, Charts, and Validation

## 1. Analysis populations

Report results for these populations separately before any combined view:

1. All relevant original content.
2. Replies/comments as public reaction.
3. Reposts/quotes as amplification.
4. News and official sources.
5. High-confidence geolocated content.
6. Each platform and language with sufficient sample size.

Do not allow a high-volume platform to silently define the combined trend. The combined series must show raw counts and a platform-balanced sensitivity version.

## 2. Annotation design

- Pilot 100 records to refine labels.
- Main validation sample: at least 400 records, increased if minority classes have fewer than 30 examples.
- Stratify by source, language, 10-minute event phase, predicted sentiment, storm keyword presence, and engagement band.
- Two independent annotators label relevance, storm-only status, sentiment, emotions, information type, and damage/need evidence.
- Report Cohen's kappa for categorical labels and agreement/confusion tables. Resolve disagreements with an adjudicator.
- Keep annotation instructions and examples versioned.

## 3. Text processing

Preserve raw text. For model input, normalize Unicode, replace URLs and user handles consistently, retain emojis and negation, and do not remove stopwords by default because they can carry sentiment. Detect language before translation. Prefer a multilingual model for non-English text; use translation only as a measured fallback and report translation errors.

Benchmark:

- TweetEval/RoBERTa sentiment baseline used in the paper's methodology.
- One disaster- or crisis-domain transformer if its license and reproducibility are acceptable.
- A simple VADER/lexicon baseline as a transparent comparison.

Choose by macro F1, per-class precision/recall, calibration, and error analysis on this event. Keep sentiment probabilities for aggregation.

## 4. Temporal phases

| Phase | Definition |
| --- | --- |
| Pre-event | 09:00:00 to 09:30:28 PST on Nov 28 |
| Mainshock immediate | 09:30:29 to 10:30:28 PST |
| Same-day response | 10:30:29 to 23:59:59 PST |
| Continuing sequence | Nov 29 through the final collection cutoff |

Overlay USGS aftershocks rather than inventing fixed "during" boundaries. Use:

- 10-minute bins for the mainshock and major aftershock windows;
- hourly bins for the first 24 hours;
- daily bins afterward;
- sample-size thresholds and confidence intervals for all sentiment estimates.

The requested pre-event baseline is only 30 minutes. Treat before/after differences as descriptive. A stronger causal or recovery claim requires an additional comparable-period baseline, which is outside current scope unless approved.

## 5. Spatial analysis

- Primary joins: census tract or ZCTA when source precision supports it; otherwise county/region.
- Analyze high-, medium-, and low-confidence locations separately.
- Join PGA/PGV/MMI and DYFI response counts using documented spatial aggregation.
- Weight or annotate DYFI comparisons by response count.
- Compare sentiment/emotion changes with hazard, verified impacts, and SVI using Pearson and Spearman correlations, robust confidence intervals, and false-discovery-rate correction.
- Never plot exact personal coordinates in public artifacts.

## 6. Integrated Vulnerability Index

Reproduce the paper's baseline only as one specification:

`IVI = 0.5 * SVI + 0.5 * normalized_distress_change`

Then run weights `(0.25, 0.75)`, `(0.5, 0.5)`, and `(0.75, 0.25)`, alternative normalization, and minimum-author thresholds. Report rank stability and flag places whose rank depends heavily on one assumption.

## 7. Reaction analysis

- Snapshot engagement at collection and, where permitted, one later fixed horizon.
- Compare like/repost/reply/view rates only within platform and control for post age.
- Use medians and quantiles because reaction counts are heavy-tailed.
- Separate authority/news accounts from general users.
- Treat engagement as attention, not agreement or sentiment.

## 8. Image analysis

Optional after text pipeline validation:

- deduplicate images by exact and perceptual hash;
- OCR public signs/screenshots when permitted;
- classify broad evidence types: damage, official map/alert, news graphic, meme, unrelated weather, other;
- manually validate a stratified sample;
- never use face recognition, biometric inference, or identity matching.

Image-derived findings must be reported separately from text sentiment unless a validated multimodal model is selected.

## 9. Required charts

1. Data-source funnel: retrieved, duplicate, storm-only, irrelevant, retained.
2. Post/comment volume over time with mainshock and aftershock markers.
3. Positive/neutral/negative probabilities over time with confidence bands.
4. Emotion prevalence over time, including fear/anxiety and relief.
5. Topic/need categories by phase and platform.
6. Storm exclusion audit/confusion matrix.
7. Platform comparison using identical time bins and normalized shares.
8. Reaction distributions and engagement growth by content type.
9. High-confidence sentiment/emotion maps with sample-size overlays.
10. Sentiment versus PGA, PGV, and DYFI scatterplots with response-count encoding.
11. Sentiment/emotion versus SVI plots and maps.
12. IVI map and rank-sensitivity chart.
13. Language mix and multilingual model performance.
14. Optional image-evidence category chart and de-identified examples.

Every chart needs title, units, time zone, sample size, cutoff, source coverage, suppression note, and a data-file reference.

## 10. Statistical and quality safeguards

- Pre-register primary outcomes and comparisons before looking at final results.
- Report missingness and selection by source, location availability, language, and time.
- Use bootstrap intervals clustered by author/thread when dependence is material.
- Correct families of exploratory tests for multiple comparisons.
- Run sensitivity analyses with reposts included/excluded, platform-balanced weights, relevance thresholds, language subsets, and location-confidence tiers.
- Avoid claims about all Los Angeles residents; the sample represents observed public platform activity.

## 11. Acceptance checks

- Model card includes training source, license, versions, validation sample, metrics, and known errors.
- All reported numbers reproduce from versioned aggregates.
- Chart labels and time zones are consistent.
- No storm-only example appears in the retained earthquake corpus unless labeled mixed and justified.
- No public output exposes raw author IDs, usernames, exact coordinates, private content, or disallowed full-text/media redistribution.
